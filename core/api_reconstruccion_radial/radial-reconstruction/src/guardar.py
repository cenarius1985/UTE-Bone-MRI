"""
Módulo de guardado organizado por formatos de archivo
Organiza las reconstrucciones por algoritmo y tipo de datos (magnitude, phase, real)
"""

import numpy as np
import os
import cv2
import pydicom
from datetime import datetime
from .utils import normalize_to_16bit_global, parse_te_ms

# ===== FUNCIONES BASE PARA CREACIÓN DE DIRECTORIOS =====

def create_algorithm_directories(base_output_dir, algorithm_name):
    """
    Crea la estructura de directorios para un algoritmo específico
    Organizada por formato y luego por tipo de datos
    
    Args:
        base_output_dir (str): Directorio base de salida
        algorithm_name (str): Nombre del algoritmo ('cs', 'sense', 'rss')
    
    Returns:
        dict: Diccionario con las rutas de cada tipo de formato y datos
    """
    algorithm_dir = os.path.join(base_output_dir, algorithm_name)
    
    directories = {
        # PNG - subdirectorios por tipo de datos
        'png_magnitude': os.path.join(algorithm_dir, 'png', 'magnitude'),
        'png_phase': os.path.join(algorithm_dir, 'png', 'phase'),
        'png_real': os.path.join(algorithm_dir, 'png', 'real'),
        
        # NumPy - subdirectorios por tipo de datos
        'npy_magnitude': os.path.join(algorithm_dir, 'numpy', 'magnitude'),
        'npy_phase': os.path.join(algorithm_dir, 'numpy', 'phase'),
        'npy_real': os.path.join(algorithm_dir, 'numpy', 'real'),
        'npy_imaginary': os.path.join(algorithm_dir, 'numpy', 'imaginary'),
        'npy_complex': os.path.join(algorithm_dir, 'numpy', 'complex'),
        
        # DICOM - subdirectorios por tipo de datos
        'dcm_magnitude': os.path.join(algorithm_dir, 'dcm', 'magnitude'),
        'dcm_phase': os.path.join(algorithm_dir, 'dcm', 'phase'),
        'dcm_real': os.path.join(algorithm_dir, 'dcm', 'real')
    }
    
    # Crear todos los directorios
    for dir_path in directories.values():
        os.makedirs(dir_path, exist_ok=True)
    
    return directories

# ===== FUNCIONES PARA EXTRAER DIFERENTES REPRESENTACIONES =====

def extract_magnitude(complex_data):
    """Extrae la magnitud de datos complejos"""
    return np.abs(complex_data)

def extract_phase(complex_data):
    """Extrae la fase de datos complejos"""
    return np.angle(complex_data)

def extract_real(complex_data):
    """Extrae la parte real de datos complejos"""
    return np.real(complex_data)

def extract_imaginary(complex_data):
    """Extrae la parte imaginaria de datos complejos"""
    return np.imag(complex_data)

def extract_complex(complex_data):
    """Convierte a numpy array complejo"""
    return complex_data

# ===== FUNCIONES DE GUARDADO POR FORMATO =====

def save_as_png(image_data, output_path, colormap='gray', normalize_16bit=True, global_max=None, echo_scale_factor=1.0, forced_min=None, forced_max=None):
    """
    Guarda imagen como PNG normalizada a 16 bits conservando las propiedades
    
    Args:
        image_data (numpy.ndarray): Datos de la imagen (real)
        output_path (str): Ruta de salida
        colormap (str): Mapa de colores ('gray', 'jet', etc.)
        normalize_16bit (bool): Si normalizar a rango 16 bits (localmente)
        global_max (float): Valor máximo global para normalización uniforme (anula normalize_16bit local)
        echo_scale_factor (float): Factor de amplificación por eco (default=1.0). Solo aplica con global_max.
        forced_min (float): Valor mínimo forzado para normalización (útil para fase)
        forced_max (float): Valor máximo forzado para normalización (útil para fase)
    """
    try:
        if global_max is not None:
            # Normalización Global con corrección por eco (Prioridad Alta)
            # echo_scale_factor=1.0 para el primer eco, >1.0 para ecos tardíos
            normalized_img = normalize_to_16bit_global(image_data, global_max, echo_scale_factor=echo_scale_factor)
            
        elif normalize_16bit:
            # Normalización Local o Forzada
            
            # Determinar rango
            if forced_min is not None and forced_max is not None:
                img_min = forced_min
                img_max = forced_max
            else:
                img_min = np.min(image_data)
                img_max = np.max(image_data)
            
            if img_min == img_max:
                normalized_img = np.zeros_like(image_data, dtype=np.uint16)
            else:
                if img_min < 0:
                    # Datos con signo: mapear a rango 0-65535 preservando la estructura
                    img_range = img_max - img_min
                    # Asegurar clipping si se usan rangos forzados
                    data_clipped = np.clip(image_data, img_min, img_max)
                    normalized_img = ((data_clipped - img_min) / img_range * 65535).astype(np.uint16)
                else:
                    # Solo datos positivos: normalizar directamente a 0-65535
                    data_clipped = np.clip(image_data, img_min, img_max)
                    normalized_img = ((data_clipped - img_min) / (img_max - img_min) * 65535).astype(np.uint16)
        else:
            # Sin normalización (Raw cast)
            # Útil si los datos ya vienen en rango 0-65535 o si se quiere ver "crudo"
            normalized_img = image_data.astype(np.uint16) if image_data.dtype != np.uint16 else image_data
        
        # --- NUEVA IMPLEMENTACIÓN CON OPENCV (REAL 16-BIT) ---
        # Matplotlib (plt.savefig) renderiza la figura a 8-bit RGBA, perdiendo la profundidad de 16 bits.
        # OpenCV (cv2.imwrite) guarda la matriz numérica directamente, preservando los 16 bits.
        
        # Guardar directamente usando OpenCV
        # Nota: OpenCV usa formato BGR por defecto, pero para imágenes de 1 canal (escala de grises)
        # guarda correctamente como imagen de intensidad.
        success = cv2.imwrite(output_path, normalized_img)
        
        if success:
            print(f"PNG guardado (16-bit REAL): {output_path}")
        else:
            raise Exception("cv2.imwrite devolvió False")

    except Exception as e:
        print(f"Error guardando PNG {output_path}: {str(e)}")
        raise


def save_as_npy(data, output_path, normalize_16bit=True, global_max=None, echo_scale_factor=1.0):
    """
    Guarda datos como archivo NPY con normalización a 16 bits
    
    Args:
        data (numpy.ndarray): Datos a guardar
        output_path (str): Ruta de salida
        normalize_16bit (bool): Si normalizar a rango 16 bits preservando signos
        global_max (float): Valor máximo global para normalización uniforme (anula normalize_16bit local).
                            Usar compute_global_max() para calcularlo.
        echo_scale_factor (float): Factor de amplificación por eco (default=1.0). Solo aplica con global_max.
                            Usar compute_echo_scale_factor() para calcularlo.
    """
    try:
        if global_max is not None:
            # Normalización Global con corrección por eco (Prioridad Alta)
            # Misma lógica que PNG y DICOM: normalize_to_16bit_global()
            normalized_data = normalize_to_16bit_global(data, global_max, echo_scale_factor=echo_scale_factor)
            np.save(output_path, normalized_data)
            print(f"NPY guardado (16-bit Global, Max={global_max:.4f}, EchoScale={echo_scale_factor:.3f}): {output_path}")
        elif normalize_16bit:
            # Determinar si hay valores negativos
            data_min = np.min(data)
            data_max = np.max(data)
            
            if data_min == data_max:
                normalized_data = np.zeros_like(data, dtype=np.int16)
            elif data_min < 0:
                # Datos con signo: preservar signo y normalizar a -32768 a 32767
                max_abs = max(abs(data_min), abs(data_max))
                normalized_data = (data / max_abs * 32767).astype(np.int16)
            else:
                # Solo positivos: normalizar a 0-65535 como uint16
                normalized_data = ((data - data_min) / (data_max - data_min) * 65535).astype(np.uint16)
            
            np.save(output_path, normalized_data)
            print(f"NPY guardado (16-bit): {output_path}")
        else:
            np.save(output_path, data)
            print(f"NPY guardado (original): {output_path}")
        
    except Exception as e:
        raise

# ===== FUNCIONES DE GUARDADO DE ARCHIVOS =====

def save_to_dicom(reconstructed_image, output_path, base_dcm_path=None,
                 description='MRI Reconstruction', fov=256.0, te_ms=None,
                 tr_ms=40.0, field_t=0.55, normalize=True, global_max=None,
                 echo_scale_factor=1.0, forced_min=None, forced_max=None):
    """
    Guarda la imagen reconstruida como archivo DICOM usando un DICOM base

    Args:
        reconstructed_image (numpy.ndarray): Imagen reconstruida
        output_path (str): Ruta donde guardar el archivo DICOM
        base_dcm_path (str): Ruta al archivo DICOM base (opcional)
        description (str): Descripción de la serie
        fov (float): Campo de visión en mm (PixelSpacing = fov / dimensión)
        te_ms (float | None): Tiempo de eco REAL en ms — se parsea del nombre
            del archivo (TE<valor>us). None = no escribir EchoTime; NUNCA un
            valor inventado (el TE=100 por defecto de antes era metadata
            mentirosa en todos los ecos).
        tr_ms (float): Tiempo de repetición para la metadata.
        field_t (float): Intensidad de campo del escáner. Corrige el bug C3:
            los DICOM from-scratch declaraban 3.0 T en un escáner de 0.55 T.
        normalize (bool): Si True, escala los valores a 0-65535. Si False, guarda los valores tal cual (cast a uint16).
        global_max (float): Valor máximo global para normalización uniforme (anula normalize local)
        echo_scale_factor (float): Factor de amplificación por eco (default=1.0). Solo aplica con global_max.
        forced_min (float): Valor mínimo forzado para normalización (útil para fase)
        forced_max (float): Valor máximo forzado para normalización (útil para fase)
    """
    try:
        # Validar entrada
        if reconstructed_image is None:
            raise ValueError("La imagen reconstruida es None")
        
        # Asegurar que es 2D
        if len(reconstructed_image.shape) != 2:
            if len(reconstructed_image.shape) == 3:
                reconstructed_image = reconstructed_image[:, :, 0]
            else:
                raise ValueError(f"Forma de imagen no válida: {reconstructed_image.shape}")
        
        # Verificar que no esté vacía
        if reconstructed_image.size == 0:
            raise ValueError("La imagen está vacía")
        
        print(f"Guardando DICOM: forma={reconstructed_image.shape}, rango=[{np.min(reconstructed_image):.3f}, {np.max(reconstructed_image):.3f}]")
        
        # Cargar DICOM base si existe, sino crear desde cero
        if base_dcm_path and os.path.exists(base_dcm_path):
            print(f"  📋 Usando DICOM base: {base_dcm_path}")
            try:
                ds = pydicom.dcmread(base_dcm_path)
                print("  ✅ DICOM base cargado exitosamente")
            except Exception as e:
                print(f"  ⚠️ Error cargando DICOM base: {e}")
                print("  🔄 Creando DICOM desde cero...")
                ds = _create_dicom_from_scratch(output_path, description, fov, te_ms, tr_ms, field_t)
        else:
            print("  🆕 Creando DICOM desde cero (sin base)")
            ds = _create_dicom_from_scratch(output_path, description, fov, te_ms, tr_ms, field_t)

        # Actualizar metadatos con nueva información
        current_time = datetime.now()
        ds.StudyDate = current_time.strftime('%Y%m%d')
        ds.SeriesDescription = description
        if hasattr(ds, 'RepetitionTime'):
            ds.RepetitionTime = str(tr_ms)
        # El TE real si se conoce; sin él, no se escribe (nada inventado)
        if te_ms is not None and hasattr(ds, 'EchoTime'):
            ds.EchoTime = str(te_ms)
        
        # Configurar dimensiones de la imagen
        height, width = reconstructed_image.shape
        ds.Rows = height
        ds.Columns = width
        ds.NumberOfFrames = 1
        
        # Configurar espaciado de píxeles
        pixel_spacing = fov / max(height, width)
        ds.PixelSpacing = [pixel_spacing, pixel_spacing]
        if hasattr(ds, 'SliceThickness'):
            ds.SliceThickness = 1.0
        
        # Configurar información de píxeles para asegurar 16 bits
        ds.SamplesPerPixel = 1
        ds.PhotometricInterpretation = "MONOCHROME2"
        ds.BitsAllocated = 16
        ds.BitsStored = 16
        ds.HighBit = 15
        ds.PixelRepresentation = 0  # Unsigned
        
        # Normalización o Guardado Puro
        imagen_min = np.min(reconstructed_image)
        imagen_max = np.max(reconstructed_image)
        
        print(f"  📊 Rango original: [{imagen_min:.6f}, {imagen_max:.6f}]")
        
        if global_max is not None:
            # Normalización Global con corrección por eco (Prioridad Alta)
            imagen_scaled = normalize_to_16bit_global(reconstructed_image, global_max, echo_scale_factor=echo_scale_factor)
            print(f"  🌍 Normalización Global aplicada (Max Global: {global_max:.4f}, Echo Scale: {echo_scale_factor:.3f})")
            
        elif normalize:
            # Normalización Local o Forzada
            
            # Determinar rango
            if forced_min is not None and forced_max is not None:
                range_min = forced_min
                range_max = forced_max
            else:
                range_min = imagen_min
                range_max = imagen_max
                
            if range_min == range_max:
                # Imagen uniforme
                imagen_scaled = np.zeros_like(reconstructed_image, dtype=np.uint16)
                window_center = 32768
                window_width = 65536
            else:
                # Normalización simple pero efectiva
                if range_min < 0:
                    # Para datos con signo: mantener la proporción del rango
                    img_range = range_max - range_min
                    # Asegurar clipping si se usan rangos forzados
                    data_clipped = np.clip(reconstructed_image, range_min, range_max)
                    imagen_scaled = ((data_clipped - range_min) / img_range * 65535).astype(np.uint16)
                else:
                    # Para datos positivos: normalización directa
                    # Asegurar clipping si se usan rangos forzados
                    data_clipped = np.clip(reconstructed_image, range_min, range_max)
                    imagen_scaled = ((data_clipped - range_min) / (range_max - range_min) * 65535).astype(np.uint16)
        else:
            # MODO PURO: Guardar valores tal cual (cast a uint16)
            # ADVERTENCIA: Si los valores son floats pequeños (0-1), se guardarán como 0.
            # Se asume que el usuario sabe que sus datos están en rango visible o quiere los valores raw.
            imagen_scaled = np.clip(reconstructed_image, 0, 65535).astype(np.uint16)
            print("  ⚠️ MODO PURO: Guardando sin normalización (cast directo a uint16).")
            
        # Configurar ventana de visualización apropiada
        # Usar estadísticas robustas para mejor contraste
        img_mean = np.mean(imagen_scaled)
        img_std = np.std(imagen_scaled)
        
        window_center = int(img_mean)
        window_width = int(img_std * 4)  # 4 sigmas para capturar ~95% de los datos
        
        # Asegurar ventana mínima y máxima
        min_width = int((np.max(imagen_scaled) - np.min(imagen_scaled)) * 0.3)
        max_width = int((np.max(imagen_scaled) - np.min(imagen_scaled)) * 1.2)
        
        window_width = max(min_width, min(window_width, max_width))
        window_width = max(1000, window_width)  # Mínimo absoluto
        
        # Asegurar que esté en rango válido
        window_center = max(0, min(65535, window_center))
        window_width = max(1, min(65535, window_width))
        
        # Configurar ventana DICOM
        if global_max is not None:
            window_center, window_width = 32768, 65535
        ds.WindowCenter = str(window_center)
        ds.WindowWidth = str(window_width)
        
        # Configurar rescaling
        ds.RescaleIntercept = "0.0"
        ds.RescaleSlope = "1.0"
        if hasattr(ds, 'RescaleType'):
            ds.RescaleType = "US"
        
        # Guardar datos de píxeles
        ds.PixelData = imagen_scaled.tobytes()
        
        print(f"  ✅ DICOM configurado:")
        print(f"    📏 Dimensiones: {height}x{width}")
        print(f"    📊 Escalado: [{np.min(imagen_scaled)}, {np.max(imagen_scaled)}]")
        print(f"    🖼️ Ventana: Centro={window_center}, Ancho={window_width}")
        print(f"    💾 Tamaño datos: {len(ds.PixelData)} bytes")
        
        # Crear directorio si no existe
        output_dir = os.path.dirname(output_path)
        if output_dir:
            os.makedirs(output_dir, exist_ok=True)
        
        # Guardar archivo DICOM
        ds.save_as(output_path)
        print(f"  💾 Archivo DICOM guardado: {output_path}")
        
    except Exception as e:
        print(f"❌ Error al guardar archivo DICOM: {str(e)}")
        import traceback
        raise

def _create_dicom_from_scratch(output_path, description, fov, te_ms, tr_ms, field_t=0.55):
    """Función auxiliar para crear DICOM desde cero cuando no hay base"""
    from pydicom.dataset import Dataset, FileDataset
    from pydicom.uid import generate_uid
    
    # Crear dataset DICOM básico
    file_meta = Dataset()
    file_meta.MediaStorageSOPClassUID = '1.2.840.10008.5.1.4.1.1.4'  # MR Image Storage
    file_meta.MediaStorageSOPInstanceUID = generate_uid()
    file_meta.ImplementationClassUID = generate_uid()
    file_meta.TransferSyntaxUID = '1.2.840.10008.1.2'  # Implicit VR Little Endian
    
    # Crear el dataset principal
    ds = FileDataset(output_path, {}, file_meta=file_meta, preamble=b"\0" * 128)
    
    # Información básica del paciente
    ds.PatientName = "Reconstructed^MRI"
    ds.PatientID = "RECON001"
    ds.PatientBirthDate = "19900101"
    ds.PatientSex = "O"
    
    # Información del estudio
    current_time = datetime.now()
    ds.StudyDate = current_time.strftime('%Y%m%d')
    ds.StudyTime = current_time.strftime('%H%M%S')
    ds.StudyInstanceUID = generate_uid()
    ds.StudyID = "1"
    ds.StudyDescription = "MRI Reconstruction Study"
    
    # Información de la serie
    ds.SeriesDate = current_time.strftime('%Y%m%d')
    ds.SeriesTime = current_time.strftime('%H%M%S')
    ds.SeriesInstanceUID = generate_uid()
    ds.SeriesNumber = 1
    ds.SeriesDescription = description
    ds.Modality = "MR"
    
    # Información de la imagen
    ds.InstanceNumber = 1
    ds.SOPClassUID = '1.2.840.10008.5.1.4.1.1.4'
    ds.SOPInstanceUID = file_meta.MediaStorageSOPInstanceUID
    ds.ImageType = ["DERIVED", "SECONDARY", "OTHER"]
    
    # Parámetros MR básicos
    ds.RepetitionTime = str(tr_ms)
    # TE real si se conoce (parseado del nombre del archivo); sin patrón,
    # el campo queda ausente — nunca el 100 ms inventado de antes.
    if te_ms is not None:
        ds.EchoTime = str(te_ms)
    # Corrige el bug C3: "3.0" fijo en un escáner de 0.55 T.
    ds.MagneticFieldStrength = str(field_t)
    ds.MRAcquisitionType = "2D"
    
    return ds

# ===== FUNCIÓN PRINCIPAL DE GUARDADO ORGANIZADO =====

def save_reconstruction_organized(complex_reconstruction, algorithm_name, file_basename, base_output_dir, global_max=None, echo_scale_factor=1.0,
                                  fov_mm=256.0, tr_ms=40.0, field_t=0.55, png_max=None):
    """
    Guarda una reconstrucción en todos los formatos organizados por algoritmo y tipo de datos
    Estructura: base_output_dir/algorithm_name/{png,numpy,dcm}/{magnitude,phase,real,imaginary,complex}/

    Args:
        complex_reconstruction: Datos complejos de la reconstrucción
        algorithm_name (str): Nombre del algoritmo ('cs', 'sense', 'rss')
        file_basename (str): Nombre base del archivo — de aquí se parsea el TE real (TE<valor>us)
        base_output_dir (str): Directorio base de salida
        global_max (float): Valor máximo global para normalización uniforme (opcional)
        echo_scale_factor (float): Factor de amplificación por eco (default=1.0). >1.0 para ecos tardíos.
        fov_mm (float): FOV en mm para el PixelSpacing del DICOM.
        tr_ms (float): TR en ms para la metadata DICOM.
        field_t (float): Campo del escáner en T (0.55 en este sistema).
    """
    # TE REAL de este eco, parseado del nombre. Dato de adquisición, no ajuste.
    te_ms = parse_te_ms(file_basename)

    print(f"  📁 Guardando {algorithm_name.upper()} para {file_basename}..."
          + (f" (TE={te_ms:g} ms)" if te_ms is not None else " (sin TE en el nombre)") + "...")
    
    # Crear estructura de directorios
    dirs = create_algorithm_directories(base_output_dir, algorithm_name)
    
    # Extraer diferentes representaciones
    magnitude = extract_magnitude(complex_reconstruction)
    phase = extract_phase(complex_reconstruction) 
    real_part = extract_real(complex_reconstruction)
    imaginary_part = extract_imaginary(complex_reconstruction)
    complex_data = extract_complex(complex_reconstruction)
    
    if png_max is None:
        png_max = global_max
    # === GUARDADO EN PNG (16 bits) ===
    print(f"    💾 Guardando PNG (16-bit) organizados por tipo...")
    
    # PNG Magnitud - Usa global_max + echo_scale_factor si están disponibles
    save_as_png(magnitude, 
                os.path.join(dirs['png_magnitude'], f"{file_basename}_{algorithm_name}_magnitude.png"),
                colormap='gray', normalize_16bit=True, global_max=png_max, echo_scale_factor=echo_scale_factor)
    
    # PNG Fase - Normalización fija [-pi, pi] para consistencia angular
    # No usamos global_max (magnitud) porque la fase tiene su propio rango fijo
    save_as_png(phase, 
                os.path.join(dirs['png_phase'], f"{file_basename}_{algorithm_name}_phase.png"), 
                colormap='hsv', normalize_16bit=True, 
                forced_min=-np.pi, forced_max=np.pi)
    
    # PNG Real - Usa global_max + echo_scale_factor si están disponibles
    save_as_png(real_part, 
                os.path.join(dirs['png_real'], f"{file_basename}_{algorithm_name}_real.png"),
                colormap='gray', normalize_16bit=True, global_max=png_max, echo_scale_factor=echo_scale_factor)
    
    # Segmentación obtiene las dimensiones físicas del JSON hermano del PNG.
    import json
    spacing = [float(fov_mm)/length for length in magnitude.shape]
    for kind in ("magnitude", "phase", "real"):
        sidecar = os.path.join(dirs["png_"+kind], f"{file_basename}_{algorithm_name}_{kind}_metadata.json")
        with open(sidecar, "w", encoding="utf8") as out:
            json.dump({"dicom_metadata": {"PixelSpacing": spacing, "EchoTime": te_ms,
                       "RepetitionTime": tr_ms, "MagneticFieldStrength": field_t}}, out)

    # === GUARDADO EN NUMPY (16-bit Global para Magnitud/Real, Float32 para Fase/Imaginario/Complejo) ===
    print(f"    💾 Guardando NumPy organizados por tipo...")
    
    # Magnitud cuantitativa con un factor común para todos los ecos.
    save_as_npy(magnitude,
                os.path.join(dirs['npy_magnitude'], f"{file_basename}_{algorithm_name}_magnitude.npy"),
                normalize_16bit=True, global_max=global_max, echo_scale_factor=1.0)
    
    # NumPy Fase - Guardar como float original (rango fijo [-pi, pi], no aplica global_max)
    save_as_npy(phase, 
                os.path.join(dirs['npy_phase'], f"{file_basename}_{algorithm_name}_phase.npy"),
                normalize_16bit=False)
    
    # NumPy Real - Usa la escala común de la serie
    save_as_npy(real_part, 
                os.path.join(dirs['npy_real'], f"{file_basename}_{algorithm_name}_real.npy"),
                normalize_16bit=True, global_max=global_max, echo_scale_factor=1.0)
    
    # NumPy Imaginario - Guardar como float original
    save_as_npy(imaginary_part, 
                os.path.join(dirs['npy_imaginary'], f"{file_basename}_{algorithm_name}_imaginary.npy"),
                normalize_16bit=False)
    
    # NumPy Complejo - Guardar como float original (preservar precisión completa)
    save_as_npy(complex_data, 
                os.path.join(dirs['npy_complex'], f"{file_basename}_{algorithm_name}_complex.npy"),
                normalize_16bit=False)
    
    # === GUARDADO EN DICOM (16 bits) ===
    print(f"    💾 Guardando DICOM (16-bit) organizados por tipo...")
    
    # DICOM Magnitud - Misma escala que NPY
    save_to_dicom(magnitude,
                  os.path.join(dirs['dcm_magnitude'], f"{file_basename}_{algorithm_name}_magnitude.dcm"),
                  base_dcm_path=None,
                  description=f"MRI_{algorithm_name.upper()}_Magnitude",
                  fov=fov_mm, te_ms=te_ms, tr_ms=tr_ms, field_t=field_t,
                  normalize=True, global_max=global_max, echo_scale_factor=1.0)

    # DICOM Fase - Normalización fija [-pi, pi]
    save_to_dicom(phase,
                  os.path.join(dirs['dcm_phase'], f"{file_basename}_{algorithm_name}_phase.dcm"),
                  base_dcm_path=None,
                  description=f"MRI_{algorithm_name.upper()}_Phase",
                  fov=fov_mm, te_ms=te_ms, tr_ms=tr_ms, field_t=field_t,
                  normalize=True,
                  forced_min=-np.pi, forced_max=np.pi)

    # DICOM Real - Misma escala que NPY
    save_to_dicom(real_part,
                  os.path.join(dirs['dcm_real'], f"{file_basename}_{algorithm_name}_real.dcm"),
                  base_dcm_path=None,
                  description=f"MRI_{algorithm_name.upper()}_Real",
                  fov=fov_mm, te_ms=te_ms, tr_ms=tr_ms, field_t=field_t,
                  normalize=True, global_max=global_max, echo_scale_factor=1.0)
    
    print(f"  ✅ {algorithm_name.upper()} guardado completamente en estructura organizada (PNG, NPY, DICOM)")

# ===== FUNCIÓN PARA GUARDAR MÚLTIPLES RECONSTRUCCIONES =====

def save_all_reconstructions(recon_cs, recon_sense, recon_rss, file_basename, base_output_dir,
                             global_max_cs=None, global_max_sense=None, global_max_rss=None,
                             echo_scale_factor_cs=1.0, echo_scale_factor_sense=1.0, echo_scale_factor_rss=1.0,
                             global_max=None, fov_mm=256.0, tr_ms=40.0, field_t=0.55):
    """
    Guarda todas las reconstrucciones en formato organizado por algoritmo y tipo de datos.

    Acepta global_max por separado para cada algoritmo (cs, sense, rss) y el
    echo_scale_factor correspondiente. Si se pasa global_max (modo compatibilidad
    antiguo), se usará para los tres algoritmos con echo_scale_factor=1.0.

    Args:
        recon_cs: Reconstrucción Compressed Sensing
        recon_sense: Reconstrucción SENSE
        recon_rss: Reconstrucción Root Sum of Squares
        file_basename (str): Nombre base del archivo (de aquí sale el TE del DICOM)
        base_output_dir (str): Directorio base de salida
        global_max_cs (float): Máximo global de referencia para CS
        global_max_sense (float): Máximo global de referencia para SENSE
        global_max_rss (float): Máximo global de referencia para RSS
        echo_scale_factor_cs (float): Factor de amplificación por eco para CS
        echo_scale_factor_sense (float): Factor de amplificación por eco para SENSE
        echo_scale_factor_rss (float): Factor de amplificación por eco para RSS
        global_max (float): DEPRECADO - Máximo global compartido (retrocompatibilidad)
        fov_mm (float): FOV en mm para el PixelSpacing del DICOM (parámetro C1).
        tr_ms (float): TR en ms para la metadata DICOM (parámetro C2).
        field_t (float): Campo del escáner en T (parámetro C3; 0.55 en este sistema).
    """
    
    print(f"\n📦 === GUARDANDO RECONSTRUCCIONES ORGANIZADAS ===")
    print(f"📋 Archivo: {file_basename}")
    print(f"📁 Directorio: {base_output_dir}")
    print(f"🎯 Estructura: /algoritmo/formato/tipo_datos/ con 16 bits")

    # Retrocompatibilidad: si se pasa global_max antiguo, usarlo para los tres algoritmos
    if global_max is not None and global_max_cs is None:
        global_max_cs    = global_max
        global_max_sense = global_max
        global_max_rss   = global_max

    if global_max_cs is not None or global_max_sense is not None:
        print(f"🌍 Normalización Global Activada por algoritmo:")
        print(f"   CS    → Max={global_max_cs:.6f}  ScaleFactor={echo_scale_factor_cs:.3f}")
        print(f"   SENSE → Max={global_max_sense:.6f}  ScaleFactor={echo_scale_factor_sense:.3f}")
        print(f"   RSS   → Max={global_max_rss:.6f}  ScaleFactor={echo_scale_factor_rss:.3f}")
    else:
        print("⚠️ ADVERTENCIA: Normalización Local (por imagen). No apto para comparación cuantitativa entre imágenes.")
    
    algorithms_saved = []
    
    # Guardar cada reconstrucción con su propio global_max y echo_scale_factor
    if recon_rss is not None:
        save_reconstruction_organized(recon_rss, 'rss', file_basename, base_output_dir,
                                      global_max=global_max_rss, echo_scale_factor=echo_scale_factor_rss,
                                      fov_mm=fov_mm, tr_ms=tr_ms, field_t=field_t)
        algorithms_saved.append('RSS')

    if recon_cs is not None:
        save_reconstruction_organized(recon_cs, 'cs', file_basename, base_output_dir,
                                      global_max=global_max_cs, echo_scale_factor=echo_scale_factor_cs,
                                      fov_mm=fov_mm, tr_ms=tr_ms, field_t=field_t)
        algorithms_saved.append('CS')

    if recon_sense is not None:
        save_reconstruction_organized(recon_sense, 'sense', file_basename, base_output_dir,
                                      global_max=global_max_sense, echo_scale_factor=echo_scale_factor_sense,
                                      fov_mm=fov_mm, tr_ms=tr_ms, field_t=field_t)
        algorithms_saved.append('SENSE')
    
    print(f"\n✅ === GUARDADO COMPLETADO CON ORGANIZACIÓN DETALLADA ===")
    print(f"🔧 Algoritmos guardados: {', '.join(algorithms_saved)}")
    print(f"📊 Estructura detallada por algoritmo:")
    print(f"  📁 /algoritmo/png/")
    print(f"      ├── magnitude/  (imágenes de magnitud)")
    print(f"      ├── phase/      (imágenes de fase)")
    print(f"      └── real/       (imágenes de parte real)")
    print(f"  📁 /algoritmo/numpy/")
    print(f"      ├── magnitude/  (arrays de magnitud)")
    print(f"      ├── phase/      (arrays de fase)")
    print(f"      ├── real/       (arrays de parte real)")
    print(f"      ├── imaginary/  (arrays de parte imaginaria)")
    print(f"      └── complex/    (arrays complejos originales)")
    print(f"  📁 /algoritmo/dcm/")
    print(f"      ├── magnitude/  (DICOM de magnitud)")
    print(f"      ├── phase/      (DICOM de fase)")
    print(f"      └── real/       (DICOM de parte real)")
    print(f"📁 Ejemplo: {base_output_dir}/rss/png/magnitude/")
    print(f"🎯 Formatos: PNG (16-bit), NumPy (nativo Python), DICOM (médico)")
    print(f"✨ TODO optimizado para Python - sin dependencias de MATLAB")
    print(f"="*70)

# ===== FUNCIÓN PARA GUARDAR MÉTRICAS =====

def save_reconstruction_metrics(cs_info, sense_info, rss_info, file_basename, base_output_dir, extra=None):
    """
    Guarda las métricas de las reconstrucciones en un archivo de texto
    
    Args:
        cs_info (dict): Información de Compressed Sensing
        sense_info (dict): Información de SENSE
        rss_info (dict): Información de RSS
        file_basename (str): Nombre base del archivo
        base_output_dir (str): Directorio base de salida
    """
    
    metrics_dir = os.path.join(base_output_dir, 'metrics')
    os.makedirs(metrics_dir, exist_ok=True)
    
    metrics_file = os.path.join(metrics_dir, f"{file_basename}_metrics.txt")
    
    try:
        with open(metrics_file, 'w') as f:
            f.write(f"Métricas de Reconstrucción - {file_basename}\n")
            f.write("=" * 50 + "\n\n")
            
            if cs_info:
                f.write("COMPRESSED SENSING:\n")
                for key, value in cs_info.items():
                    f.write(f"  {key}: {value}\n")
                f.write("\n")
            
            if sense_info:
                f.write("SENSE:\n")
                for key, value in sense_info.items():
                    f.write(f"  {key}: {value}\n")
                f.write("\n")
            
            if rss_info:
                f.write("ROOT SUM OF SQUARES:\n")
                for key, value in rss_info.items():
                    f.write(f"  {key}: {value}\n")
                f.write("\n")
        
            for method, info in (extra or {}).items():
                f.write(method.upper() + "\n")
                for key, value in info.items():
                    f.write(f"  {key}: {value}\n")
        print(f"Métricas guardadas: {metrics_file}")
        
    except Exception as e:
        raise
