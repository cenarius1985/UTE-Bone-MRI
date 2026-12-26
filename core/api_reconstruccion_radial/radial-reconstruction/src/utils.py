# ===== FUNCIONES AUXILIARES DE COMPROBACIÓN DE ARCHIVOS =====
import re

import os
import glob
import numpy as np
import pandas as pd
from scipy.ndimage import uniform_filter

# Patrón Siemens del nombre de archivo .dat (un archivo por eco).
_TE_RE = re.compile(r"TE(\d+)us", re.IGNORECASE)


def parse_te_ms(filename: str):
    """
    TE en ms desde el nombre del archivo .dat (patrón ``TE<valor>us``).

    Es un dato de ADQUISICIÓN, no un parámetro de ajuste: por eso no es un
    prior editable — se lee del nombre y punto. Devuelve None si el nombre
    no trae el patrón; en ese caso el DICOM queda SIN EchoTime antes que con
    uno inventado (el 100 ms por defecto de antes era metadata mentirosa).
    """
    m = _TE_RE.search(filename)
    return int(m.group(1)) / 1000.0 if m else None

def check_required_files(data_dir, ktraj_filename='ktraj_data.npz'):
    """
    Comprueba la existencia de archivos requeridos para la reconstrucción
    
    Args:
        data_dir (str): Directorio que contiene los archivos
        ktraj_filename (str): Nombre del archivo de trayectorias k-space
    
    Returns:
        bool: True si todos los archivos existen, False en caso contrario
    """
    files_missing = False
    
    if not os.path.exists(data_dir):
        print(f"ERROR: El directorio '{data_dir}' no existe.")
        return False
    
    ktraj_path = os.path.join(data_dir, ktraj_filename)
    
    if not os.path.exists(ktraj_path):
        print(f"ERROR: No se encontró el archivo de trayectorias k-space: {ktraj_path}")
        files_missing = True
    else:
        print(f"OK: Archivo de trayectorias k-space encontrado: {ktraj_path}")
    
    if files_missing:
        print("ATENCIÓN: Faltan archivos necesarios para la reconstrucción.")
        print("Por favor, asegúrate de que el archivo de trayectorias k-space existe antes de continuar.")
        return False
    
    return True

def find_data_files(data_dir):
    """
    Busca archivos de datos (.dat y *kspace_data_Python.npy) en el directorio especificado
    Prioriza archivos extraídos en la carpeta 'extracted_rawdata' si existe
    
    Args:
        data_dir (str): Directorio donde buscar los archivos
    
    Returns:
        list: Lista de rutas a los archivos encontrados
    """
    # Primero verificar si existe la carpeta de datos extraídos
    extracted_data_dir = os.path.join(data_dir, 'extracted_rawdata')
    
    if os.path.exists(extracted_data_dir):
        print(f"Encontrada carpeta de datos extraídos: {extracted_data_dir}")
        # Buscar archivos extraídos en la carpeta específica
        npy_files = glob.glob(os.path.join(extracted_data_dir, '*kspace_data_Python.npy'))
        
        if npy_files:
            print(f"Se encontraron {len(npy_files)} archivos extraídos para procesar")
            print("Usando archivos de raw data extraídos previamente.")
            return npy_files
        else:
            print("La carpeta extracted_rawdata existe pero no contiene archivos válidos.")
    
    # Si no hay carpeta extracted_rawdata o está vacía, buscar archivos originales
    print("Buscando archivos originales en el directorio principal...")
    
    # Buscar todos los archivos .dat en el directorio
    dat_files = glob.glob(os.path.join(data_dir, '*.dat'))
    
    # También buscar archivos .npy que podrían contener datos raw en el directorio principal
    npy_files = glob.glob(os.path.join(data_dir, '*kspace_data_Python.npy'))
    
    all_files = dat_files + npy_files
    
    if not all_files:
        print(f"No se encontraron archivos .dat o *kspace_data_Python.npy en el directorio {data_dir}")
        print("Asegúrate de que:")
        print("  1. Los archivos .dat originales están en el directorio")
        print("  2. O ejecuta primero la extracción de raw data")
    else:
        print(f"Se encontraron {len(all_files)} archivos para procesar")
        if dat_files:
            print(f"  - {len(dat_files)} archivos .dat originales")
        if npy_files:
            print(f"  - {len(npy_files)} archivos .npy extraídos")
    
    return all_files

# ===== FUNCIONES DE MÉTRICAS Y ANÁLISIS =====
def calculate_score_with_profile(metrics, profile="balanced"):
    """
    Calcula puntuación con diferentes perfiles de evaluación
    
    Profiles:
    - "balanced": Evaluación balanceada (por defecto)
    - "clinical": Prioriza nitidez y SNR para diagnóstico
    - "research": Prioriza información preservada y uniformidad
    - "speed": Tolera más artefactos, prioriza rapidez
    """
    
    profiles = {
        "balanced": {
            'entropy': 0.15,
            'snr': 0.25, 
            'sharpness': 0.20,
            'uniformity': 0.15,
            'tv': 0.15,
            'artifacts': 0.10
        },
        "clinical": {  # Para diagnóstico clínico
            'entropy': 0.10,
            'snr': 0.35,      # SNR MUY importante
            'sharpness': 0.30, # Nitidez CRÍTICA
            'uniformity': 0.10,
            'tv': 0.10,
            'artifacts': 0.05
        },
        "research": {  # Para investigación
            'entropy': 0.25,   # Información MUY importante
            'snr': 0.20,
            'sharpness': 0.15,
            'uniformity': 0.25, # Uniformidad CRÍTICA
            'tv': 0.10,
            'artifacts': 0.05
        },
        "speed": {     # Para reconstrucción rápida
            'entropy': 0.20,
            'snr': 0.30,
            'sharpness': 0.25,
            'uniformity': 0.20,
            'tv': 0.05,        # Menos exigente con suavidad
            'artifacts': 0.00  # Tolera artefactos
        }
    }
    
    weights = profiles.get(profile, profiles["balanced"])
    
    score = (
        metrics['entropy'] * weights['entropy'] +
        metrics['snr'] * weights['snr'] +
        metrics['sharpness'] * 100 * weights['sharpness'] +
        metrics['uniformity'] * weights['uniformity'] +
        (1 - metrics['tv']) * weights['tv'] +
        (1 - metrics['artifact_index']) * weights['artifacts']
    )
    
    return score

def calculate_metrics(image, include_score=True, profile="balanced"):
    """
    Calcula métricas robustas para la imagen reconstruida de MRI con evaluación integrada
    
    Args:
        image: Imagen reconstruida (tensor complejo)
        include_score: Si incluir el cálculo de puntuación automática
        profile: Perfil de evaluación ("balanced", "clinical", "research", "speed")
    
    Returns:
        dict: Diccionario con las métricas calculadas y opcionalmente la puntuación
    """
    try:
        # Convertir a numpy y obtener magnitud
        image_mag = np.abs(image)
        # Verificar que la imagen tenga las dimensiones correctas
        if len(image_mag.shape) != 2:
            print(f"WARNING: Imagen tiene forma {image_mag.shape}, esperaba 2D")
            if len(image_mag.shape) == 3:
                image_mag = image_mag[:, :, 0]  # Tomar primer canal
            else:
                raise ValueError(f"Forma de imagen no soportada: {image_mag.shape}")
        
        # Verificar que la imagen no esté vacía
        if image_mag.size == 0:
            raise ValueError("La imagen está vacía")
        
        # Normalización robusta para evitar problemas numéricos
        image_min, image_max = np.percentile(image_mag, [1, 99])
        if image_max == image_min:
            print("WARNING: Imagen tiene intensidad constante")
            image_norm = np.zeros_like(image_mag)
        else:
            image_norm = np.clip((image_mag - image_min) / (image_max - image_min + 1e-10), 0, 1)
        
        # Obtener dimensiones de forma segura
        height, width = image_norm.shape
        
        # 1. Variación Total (TV) - menor es mejor para suavidad
        if width > 1 and height > 1:
            grad_x = np.diff(image_norm, axis=1)
            grad_y = np.diff(image_norm, axis=0)
            tv = (np.sum(np.sqrt(grad_x**2)) + np.sum(np.sqrt(grad_y**2))) / (height * width)
        else:
            tv = 0.0
        
        # 2. Entropía corregida - mayor es mejor para conservar detalles
        hist, _ = np.histogram(image_norm.flatten(), bins=256, range=(0, 1), density=True)
        hist = hist + 1e-10  # Evitar log(0)
        hist = hist / np.sum(hist)  # Normalizar para que sume 1
        entropy = -np.sum(hist * np.log2(hist))
        
        # 3. Contraste RMS - mayor es mejor
        mean_intensity = np.mean(image_norm)
        contrast_rms = np.sqrt(np.mean((image_norm - mean_intensity)**2))
        
        # 4. Sharpness usando gradiente total - mayor es mejor para nitidez
        if width > 1 and height > 1:
            grad_x = np.diff(image_norm, axis=1)
            grad_y = np.diff(image_norm, axis=0)
            # Asegurar que las dimensiones coincidan
            min_h = min(grad_x.shape[0], grad_y.shape[0])
            min_w = min(grad_x.shape[1], grad_y.shape[1])
            grad_magnitude = np.sqrt(grad_x[:min_h, :min_w]**2 + grad_y[:min_h, :min_w]**2)
            sharpness = np.mean(grad_magnitude)
        else:
            sharpness = 0.0
        
        # 5. SNR mejorado usando ROI central vs esquinas
        roi_size = max(min(height, width) // 6, 1)  # Asegurar ROI mínimo de 1
        center_h, center_w = height // 2, width // 2
        
        # ROI central (señal)
        h_start = max(0, center_h - roi_size)
        h_end = min(height, center_h + roi_size)
        w_start = max(0, center_w - roi_size)
        w_end = min(width, center_w + roi_size)
        
        signal_roi = image_norm[h_start:h_end, w_start:w_end]
        signal = np.mean(signal_roi)
        
        # Esquinas para ruido
        corner_size = max(roi_size // 2, 1)
        noise_regions = []
        
        # Superior izquierda
        if height >= corner_size and width >= corner_size:
            noise_regions.append(image_norm[:corner_size, :corner_size])
        
        # Superior derecha
        if height >= corner_size and width >= corner_size:
            noise_regions.append(image_norm[:corner_size, -corner_size:])
        
        # Inferior izquierda
        if height >= corner_size and width >= corner_size:
            noise_regions.append(image_norm[-corner_size:, :corner_size])
        
        # Inferior derecha
        if height >= corner_size and width >= corner_size:
            noise_regions.append(image_norm[-corner_size:, -corner_size:])
        
        if noise_regions:
            noise = np.std(np.concatenate([region.flatten() for region in noise_regions]))
        else:
            noise = np.std(image_norm)
        
        snr = 20 * np.log10((signal + 1e-10) / (noise + 1e-10))
        
        # 6. SSIM aproximado
        try:
            window_size = min(11, min(height, width) // 4)  # Adaptar tamaño de ventana
            if window_size >= 3:
                mu = uniform_filter(image_norm, size=window_size)
                mu_sq = uniform_filter(image_norm**2, size=window_size)
                sigma_sq = mu_sq - mu**2
                structure_index = np.mean(sigma_sq) / (np.var(image_norm) + 1e-10)
                ssim_approx = np.clip(structure_index, 0, 1)
            else:
                ssim_approx = 0.5
        except:
            ssim_approx = 0.5
        
        # 7. Edge Preservation
        try:
            import scipy.ndimage
            sobel_x = scipy.ndimage.sobel(image_norm, axis=1)
            sobel_y = scipy.ndimage.sobel(image_norm, axis=0)
            edge_magnitude = np.sqrt(sobel_x**2 + sobel_y**2)
            edge_preservation = np.mean(edge_magnitude)
        except:
            edge_preservation = contrast_rms  # Fallback
        
        # 8. Artifact Index para detectar artefactos radiales
        try:
            center = np.array([height // 2, width // 2])
            y, x = np.ogrid[:height, :width]
            
            max_radius = min(height, width) // 2
            ring_profiles = []
            
            for r in range(max_radius//4, max_radius, max(1, max_radius//8)):
                mask = ((x - center[1])**2 + (y - center[0])**2 >= r**2) & \
                       ((x - center[1])**2 + (y - center[0])**2 < (r + max(1, max_radius//8))**2)
                if np.any(mask):
                    ring_profiles.append(np.mean(image_norm[mask]))
            
            if len(ring_profiles) > 1:
                artifact_index = np.std(ring_profiles) / (np.mean(ring_profiles) + 1e-10)
            else:
                artifact_index = 0.0
        except:
            artifact_index = 0.0
        
        # 9. Frequency Balance
        try:
            fft_image = np.fft.fft2(image_norm)
            fft_shift = np.fft.fftshift(fft_image)
            magnitude_spectrum = np.abs(fft_shift)
            
            center = np.array([height // 2, width // 2])
            y, x = np.ogrid[:height, :width]
            distances = np.sqrt((x - center[1])**2 + (y - center[0])**2)
            
            low_freq_mask = distances < min(height, width) // 8
            mid_freq_mask = (distances >= min(height, width) // 8) & \
                            (distances < min(height, width) // 4)
            
            low_freq_energy = np.sum(magnitude_spectrum[low_freq_mask])
            mid_freq_energy = np.sum(magnitude_spectrum[mid_freq_mask])
            total_energy = np.sum(magnitude_spectrum)
            
            freq_balance = mid_freq_energy / (total_energy + 1e-10)
        except:
            freq_balance = 0.3  # Valor por defecto
        
        # 10. Uniformidad
        try:
            # Región interna para medir uniformidad
            h_quarter = height // 4
            w_quarter = width // 4
            if h_quarter > 0 and w_quarter > 0:
                inner_region = image_norm[h_quarter:3*h_quarter, w_quarter:3*w_quarter]
                uniformity = 1.0 / (1.0 + np.std(inner_region))
            else:
                uniformity = 1.0 / (1.0 + np.std(image_norm))
        except:
            uniformity = 0.5
        
        # Crear diccionario base con métricas
        metrics = {
            'tv': float(tv),
            'entropy': float(entropy),
            'contrast_rms': float(contrast_rms),
            'sharpness': float(sharpness),
            'snr': float(snr),
            'ssim_approx': float(ssim_approx),
            'edge_preservation': float(edge_preservation),
            'artifact_index': float(artifact_index),
            'freq_balance': float(freq_balance),
            'uniformity': float(uniformity)
        }
        
        # Agregar puntuación si se solicita
        if include_score:
            score = calculate_score_with_profile(metrics, profile)
            metrics['score'] = float(score)
            metrics['profile_used'] = profile
        
        return metrics
        
    except Exception as e:
        print(f"Error en calculate_metrics: {str(e)}")
        # Retornar valores por defecto en caso de error
        base_metrics = {
            'tv': 0.0,
            'entropy': 0.0,
            'contrast_rms': 0.0,
            'sharpness': 0.0,
            'snr': 0.0,
            'ssim_approx': 0.0,
            'edge_preservation': 0.0,
            'artifact_index': 0.0,
            'freq_balance': 0.0,
            'uniformity': 0.0
        }
        
        if include_score:
            base_metrics['score'] = 0.0
            base_metrics['profile_used'] = profile
            
        return base_metrics

def save_metrics_to_excel(metrics_data, output_path):
    """
    Guarda las métricas en un archivo Excel
    
    Args:
        metrics_data (list): Lista de diccionarios con las métricas y datos de archivo
        output_path (str): Ruta donde guardar el archivo Excel
    """
    try:
        # Crear un DataFrame con los datos
        df = pd.DataFrame(metrics_data)
        
        # Guardar en Excel
        df.to_excel(output_path, index=False)
        print(f"Métricas guardadas en: {output_path}")
    except Exception as e:
        raise

# ===== FUNCIONES DE NORMALIZACIÓN GLOBAL (16 BITS) =====

def compute_global_max(images_list, percentile=99.9):
    """
    Calcula el valor de referencia de intensidad a través de una lista de imágenes.
    Usa un percentil robusto (por defecto 99.9) en lugar del máximo absoluto para
    evitar que picos espurios de reconstrucción radial (artefactos Gibbs, streaking)
    inflen el factor de escala y compriman la señal real a valores cercanos a 0.

    En adquisición radial, es común que haya picos de alta intensidad en el k-space
    central que producen artefactos locales brillantes. El máximo absoluto np.max()
    quedaría dominado por esos picos, mientras que el percentil 99.9 ignora el 0.1%
    más brillante y representa mejor la señal fisiológica real.
    
    Args:
        images_list (list): Lista de imágenes (numpy arrays o tensores)
        percentile (float): Percentil a usar como referencia (default=99.9).
                            99.9 es robusto a picos, 100 equivale al máximo absoluto.
        
    Returns:
        float: El valor de referencia encontrado en todo el conjunto
    """
    global_max = 0.0
    
    print(f"Calculando máximo global (percentil {percentile}) para normalización uniforme...")
    
    for img in images_list:
        data = np.asarray(img)
        # Si es complejo, usar magnitud
        if np.iscomplexobj(data):
            data = np.abs(data)

        # Usar percentil robusto en lugar de np.max() para ignorar picos espurios
        # que son frecuentes en reconstrucción radial (artefactos de streaking, etc.)
        local_max = float(np.percentile(data, percentile))
        
        if local_max > global_max:
            global_max = local_max
            
    print(f"  ✅ Máximo global (p{percentile}) encontrado: {global_max:.6f}")
    return global_max


def compute_echo_scale_factor(echo_max, reference_max, max_amplification=8.0):
    """
    Calcula el factor de escala por eco para compensar el decaimiento exponencial
    natural de la señal MRI a lo largo de los tiempos de eco (T2/T2* mapping).

    El primer eco tiene la señal más alta (≈S₀). Los ecos posteriores decaen como:
        S(TE) = S₀ · exp(-TE / T2*)

    Sin corrección, al normalizar todos los ecos con el mismo global_max del primer eco,
    los ecos tardíos quedan comprimidos en los valores bajos del rango de 16 bits,
    lo cual destruye el contraste entre tejidos (grasa vs. músculo vs. médula).

    Este factor amplifica los ecos tardíos proporcionalmente a cuánto han decaído,
    preservando las diferencias de contraste entre tejidos en todo el rango dinámico.

    Args:
        echo_max (float): Máximo del eco actual (estimado con compute_global_max).
                          Representa el nivel de señal del eco actual.
        reference_max (float): Máximo del primer eco (menor TE) — referencia de S₀.
                               Debe calcularse con compute_global_max([primer_echo]).
        max_amplification (float): Factor máximo permitido (protección anti-ruido).
                                   Valor sugerido: 8.0 (3 bits extra de dinámica).
                                   Para SNR alto, puede aumentarse a 16.0.
                                   Para datos ruidosos, reducir a 4.0.
    Returns:
        float: Factor de escala (1.0 para el primer eco, >1.0 para ecos tardíos).
               Valores fuera del rango [1.0, max_amplification] se clipean.
    """
    if echo_max <= 0 or reference_max <= 0:
        return 1.0
    factor = reference_max / echo_max
    # Clipping: mínimo 1.0 (nunca comprimir el primer eco) y máximo limitado
    # para evitar amplificar ruido en ecos muy tardíos con SNR bajo
    return float(np.clip(factor, 1.0, max_amplification))

def normalize_to_16bit_global(image, global_max, echo_scale_factor=1.0):
    """
    Escala una imagen a 16 bits (0-65535) usando un factor global de la serie.
    Esto preserva las diferencias de intensidad relativa entre diferentes imágenes
    (esencial para T2/T2* mapping multi-eco).

    El parámetro echo_scale_factor compensa el decaimiento exponencial natural
    de la señal MRI, amplificando los ecos tardíos para que la diferencia de
    contraste entre tejidos (grasa vs. músculo vs. médula) sea visible en
    todo el rango de 16 bits, no solo en los ecos tempranos.

    NOTA IMPORTANTE — la cadena correcta de valores es:
        - global_max:        calculado con compute_global_max([todos los ecos del primer eco]),
                             o con compute_global_max([todos los ecos de la serie completa]).
                             Representa la referencia de S₀ (señal no decaída).
        - echo_scale_factor: calculado con compute_echo_scale_factor(echo_max, first_echo_max).
                             Es >1.0 para ecos tardíos, =1.0 para el primer eco.
    
    Args:
        image: Imagen individual (numpy array)
        global_max (float): Valor máximo de referencia de la SERIE COMPLETA
                            (calculado con percentil robusto del primer eco / serie)
        echo_scale_factor (float): Factor de amplificación por eco (default=1.0).
                            Calcular con compute_echo_scale_factor() para T2 mapping.
        
    Returns:
        numpy.ndarray: Imagen uint16 lista para guardar como PNG o DICOM
    """
    # 1. Obtener datos crudos
    data = np.asarray(image)
    # 2. Obtener magnitud si es complejo
    if np.iscomplexobj(data):
        data = np.abs(data)
        
    # 3. Validación de seguridad
    if global_max <= 0:
        return np.zeros_like(data, dtype=np.uint16)

    # 4. Validar echo_scale_factor
    if echo_scale_factor <= 0:
        echo_scale_factor = 1.0
    
    # 5. Determinar si necesitamos manejo de signo (para Real/Imaginary/Phase)
    data_min = np.min(data)
    
    if data_min < 0:
        # Modo con Signo (para parte Real o Imaginaria): Mapear [-global_max, global_max] -> [0, 65535]
        # El 0 se mapea a 32768 (gris medio), preservando el signo de la señal.
        # echo_scale_factor se aplica simétricamente para no cambiar el punto cero.
        range_span = 2 * global_max
        scaled_data = ((data * echo_scale_factor + global_max) / range_span) * 65535.0
    else:
        # Modo Sin Signo (Magnitud): Mapear [0, global_max] -> [0, 65535]
        # echo_scale_factor amplifica los ecos tardíos para preservar contraste tisular.
        # Ejemplo: eco6 con factor=4.0 usa 4x más rango dinámico que sin corrección.
        scaled_data = (data / global_max) * echo_scale_factor * 65535.0
    
    # 6. Clipping estricto: el echo_scale_factor puede llevar pixels brillantes por encima de 65535
    #    (esto es correcto: significa que esos pixels están en saturación para ese eco, lo cual
    #     es preferible a que toda la imagen se quede en los valores bajos de 16 bits)
    scaled_data = np.clip(scaled_data, 0, 65535)
    
    # 7. Conversión a entero de 16 bits
    return scaled_data.astype(np.uint16)


