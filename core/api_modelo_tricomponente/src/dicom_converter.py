"""
Módulo para conversión de archivos DICOM a PNG manteniendo propiedades de 16-bit
"""

import numpy as np
import cv2
from pathlib import Path
from typing import Optional, Tuple, List


# Importación para DICOM
try:
    import pydicom
    DICOM_DISPONIBLE = True
    print("📋 pydicom disponible - Conversión DICOM→PNG activada")
except ImportError:
    DICOM_DISPONIBLE = False
    print("⚠️ pydicom no disponible - Para soporte DICOM instalar: pip install pydicom")

class ConvertidorDICOM:
    """
    Clase para convertir archivos DICOM a PNG manteniendo las propiedades de 16-bit
    """
    
    def __init__(self, carpeta_origen: str, carpeta_destino: str = None):
        """
        Inicializa el convertidor DICOM
        
        Args:
            carpeta_origen: Carpeta que contiene archivos DICOM
            carpeta_destino: Carpeta donde guardar PNGs (por defecto: carpeta_origen/dcm_data_png)
        """
        self.carpeta_origen = Path(carpeta_origen)
        
        if carpeta_destino:
            self.carpeta_destino = Path(carpeta_destino)
        else:
            self.carpeta_destino = self.carpeta_origen / "dcm_data_png"
        
        # Crear carpeta destino si no existe
        self.carpeta_destino.mkdir(exist_ok=True)
                
        print(f"🔄 Convertidor DICOM inicializado")
        print(f"   📁 Origen: {self.carpeta_origen}")
        print(f"   💾 Destino: {self.carpeta_destino}")

    def save_as_png(self, image: np.ndarray, output_path: str, rescale: bool = False) -> bool:
        """
        Guarda la imagen como archivo PNG en escala de grises de 16 bits REAL
        
        Args:
            image (numpy.ndarray): Imagen a guardar (debe ser uint16)
            output_path (str): Ruta donde guardar la imagen
            rescale (bool): Si True, reescala min-max a 0-65535. Si False, solo hace cast.
            
        Returns:
            bool: True si se guardó exitosamente, False en caso contrario
        """
        try:
            # Verificar que la imagen sea uint16 para garantizar 16 bits
            if image.dtype != np.uint16:
                print(f"    ⚠️ Imagen no es uint16, convirtiendo desde {image.dtype}")
                
                if rescale:
                    # Normalizar y convertir a uint16
                    img_min = np.min(image)
                    img_max = np.max(image)
                    
                    if img_min == img_max:
                        image_16bit = np.zeros_like(image, dtype=np.uint16)
                        print(f"    ⚠️ Imagen constante (min=max={img_min}), guardando como ceros")
                    else:
                        image_16bit = ((image - img_min) / (img_max - img_min) * 65535).astype(np.uint16)
                        print(f"    ✅ Convertida a uint16 con reescalado: [{img_min:.1f}, {img_max:.1f}] → [0, 65535]")
                else:
                    # Solo convertir tipo, asumiendo valores correctos
                    image_16bit = image.astype(np.uint16)
                    print(f"    ✅ Convertida a uint16 sin reescalado")
            else:
                image_16bit = image
                print(f"    ✅ Imagen ya es uint16, rango: [{np.min(image)}, {np.max(image)}]")
            
            # Guardar usando OpenCV que sí preserva 16 bits en PNG
            success = cv2.imwrite(output_path, image_16bit)
            
            if success:
                # Verificar que se guardó correctamente
                imagen_verificacion = cv2.imread(output_path, cv2.IMREAD_UNCHANGED)
                if imagen_verificacion is not None:
                    print(f"    💾 PNG 16-bit guardado: {Path(output_path).name}")
                    print(f"    🔍 Verificación: dtype={imagen_verificacion.dtype}, shape={imagen_verificacion.shape}")
                    print(f"    🔢 Rango final: [{np.min(imagen_verificacion)}, {np.max(imagen_verificacion)}]")
                    return True
                else:
                    print(f"    ❌ Error: no se puede leer el archivo guardado")
                    return False
            else:
                print(f"    ❌ cv2.imwrite falló")
                return False
            
        except Exception as e:
            print(f"    ❌ Error al guardar PNG: {str(e)}")
            return False

    def validar_conversion_png(self, archivo_png: Path) -> bool:
        """
        Valida que el archivo PNG se haya generado correctamente como 16-bit.
        
        Args:
            archivo_png: Ruta al archivo PNG generado
            
        Returns:
            bool: True si la conversión es válida, False en caso contrario
        """
        try:
            # Verificar que el archivo existe
            if not archivo_png.exists():
                print(f"    ❌ El archivo PNG no existe: {archivo_png}")
                return False
            
            # Verificar tamaño del archivo (muy pequeño indicaría problema)
            tamaño_kb = archivo_png.stat().st_size / 1024
            if tamaño_kb < 1:  # Menos de 1KB probablemente sea un error
                print(f"    ⚠️ Archivo PNG muy pequeño ({tamaño_kb:.1f}KB): {archivo_png.name}")
                return False
            
            # Cargar la imagen SIN conversión automática para verificar tipo real
            imagen_test = cv2.imread(str(archivo_png), cv2.IMREAD_UNCHANGED)
            if imagen_test is None:
                print(f"    ❌ No se puede leer el PNG generado: {archivo_png.name}")
                return False
            
            # VERIFICACIÓN CRÍTICA: debe ser uint16 para 16 bits
            if imagen_test.dtype != np.uint16:
                print(f"    ❌ PNG NO es 16-bit! dtype={imagen_test.dtype}: {archivo_png.name}")
                print(f"        💡 Se guardó como {imagen_test.dtype} en lugar de uint16")
                return False
            
            # Verificar que la imagen no sea completamente negra
            valores_unicos = np.unique(imagen_test)
            if len(valores_unicos) == 1 and valores_unicos[0] == 0:
                print(f"    ⚠️ La imagen PNG está completamente negra: {archivo_png.name}")
                return False
            
            # Verificar que use el rango de 16 bits
            min_val = np.min(imagen_test)
            max_val = np.max(imagen_test)
            rango_usado = max_val - min_val
            
            print(f"    ✅ PNG 16-bit validado: {archivo_png.name} ({tamaño_kb:.1f}KB)")
            print(f"    📊 Tipo: {imagen_test.dtype}, Shape: {imagen_test.shape}")
            print(f"    📈 Rango: [{min_val}, {max_val}] (dinámico: {rango_usado})")
            
            return True
            
        except Exception as e:
            print(f"    ❌ Error validando PNG {archivo_png.name}: {str(e)}")
            return False


    def extraer_primera_imagen_2d(self, imagen_original):
        """
        Extrae la primera imagen 2D de un array que puede ser multi-slice
        
        Args:
            imagen_original: Array numpy con datos de imagen DICOM
            
        Returns:
            Tuple: (imagen_2d, info_extraccion)
        """
        info_extraccion = {
            'shape_original': imagen_original.shape,
            'dimensiones_originales': len(imagen_original.shape),
            'tipo_original': str(imagen_original.dtype)
        }
        
        # Si es una imagen multi-dimensional, tomar la primera slice
        if len(imagen_original.shape) == 2:
            # Ya es 2D
            imagen_2d = imagen_original
            info_extraccion['metodo'] = 'ya_2d'
            print(f"    📋 Imagen ya es 2D: {imagen_original.shape}")
            
        elif len(imagen_original.shape) == 3:
            # 3D: tomar primera slice
            imagen_2d = imagen_original[0]
            info_extraccion['metodo'] = '3d_primera_slice'
            print(f"    📋 Imagen 3D detectada, usando primera slice: {imagen_original.shape} → {imagen_2d.shape}")
            
        elif len(imagen_original.shape) == 4:
            # 4D: tomar primera slice del primer volumen
            imagen_2d = imagen_original[0, 0]
            info_extraccion['metodo'] = '4d_primera_slice_primer_volumen'
            print(f"    📋 Imagen 4D detectada, usando primera slice del primer volumen: {imagen_original.shape} → {imagen_2d.shape}")
            
        else:
            # Para dimensiones mayores, tomar los primeros índices
            indices = tuple([0] * (len(imagen_original.shape) - 2))
            imagen_2d = imagen_original[indices]
            info_extraccion['metodo'] = f'{len(imagen_original.shape)}d_primeros_indices'
            print(f"    📋 Imagen {len(imagen_original.shape)}D detectada, usando primeros índices: {imagen_original.shape} → {imagen_2d.shape}")
        
        # Verificar que el resultado final es 2D
        if len(imagen_2d.shape) != 2:
            raise ValueError(f"No se pudo extraer imagen 2D. Resultado: {imagen_2d.shape}")
        
        info_extraccion['shape_final'] = imagen_2d.shape
        return imagen_2d, info_extraccion

    def analizar_rango_global(self, archivos_dicom: List[Path]) -> dict:
        """
        Escanea todos los archivos DICOM para encontrar el rango global de valores.
        Esto es crítico para preservar la escala relativa entre imágenes (T2*).
        
        Args:
            archivos_dicom: Lista de rutas a archivos DICOM
            
        Returns:
            Diccionario con min_global, max_global y tipo_dato_comun
        """
        if not DICOM_DISPONIBLE:
            return {}
            
        print(f"\n🌍 Analizando rango global de {len(archivos_dicom)} imágenes...")
        min_global = float('inf')
        max_global = float('-inf')
        tipos_encontrados = set()
        
        for archivo in archivos_dicom:
            try:
                ds = pydicom.dcmread(str(archivo), stop_before_pixels=False)
                if hasattr(ds, 'pixel_array'):
                    arr = ds.pixel_array
                    min_val = float(np.min(arr))
                    max_val = float(np.max(arr))
                    
                    if min_val < min_global: min_global = min_val
                    if max_val > max_global: max_global = max_val
                    tipos_encontrados.add(str(arr.dtype))
            except Exception as e:
                print(f"    ⚠️ Error leyendo {archivo.name}: {e}")
                
        print(f"    📊 Rango Global Detectado: [{min_global}, {max_global}]")
        print(f"    types Tipos de datos encontrados: {tipos_encontrados}")
        
        return {
            'min_global': min_global,
            'max_global': max_global,
            'tipos': list(tipos_encontrados)
        }

    def preparar_imagen_16bit_para_png(self, imagen: np.ndarray, info_global: dict = None) -> Tuple[np.ndarray, dict]:
        """
        Prepara la imagen DICOM manteniendo las propiedades de 16 bits
        Usa normalización global si está disponible
        
        Args:
            imagen: Array numpy con datos de imagen DICOM
            info_global: Diccionario con min_global y max_global para escalado consistente
            
        Returns:
            Tuple: (imagen_uint16, info_conversion)
        """
        # Primero extraer imagen 2D (siempre la primera slice)
        imagen_2d, info_extraccion = self.extraer_primera_imagen_2d(imagen)
        
        info_conversion = {
            'extraccion_info': info_extraccion,
            'tipo_original': str(imagen_2d.dtype),
            'shape_original': imagen_2d.shape,
            'min_original': float(np.min(imagen_2d)),
            'max_original': float(np.max(imagen_2d))
        }
        
        # Estrategia de conversión
        if imagen_2d.dtype == np.uint16:
            # Caso ideal: Ya es uint16, preservar valores exactos
            imagen_uint16 = imagen_2d
            info_conversion['metodo'] = 'uint16_direct_preserved'
            
        elif imagen_2d.dtype == np.int16:
            # Caso int16: Desplazar a positivo si hay valores negativos, o cast si son positivos
            # Para MRI, a veces los valores son signed pero positivos.
            # Si info_global indica negativos, desplazamos.
            min_val = info_global['min_global'] if info_global else np.min(imagen_2d)
            
            if min_val < 0:
                # Desplazar para que el mínimo global sea 0
                offset = abs(min_val)
                imagen_uint16 = (imagen_2d.astype(np.int32) + offset).astype(np.uint16)
                info_conversion['metodo'] = f'int16_shifted_global_offset_{offset}'
            else:
                imagen_uint16 = imagen_2d.astype(np.uint16)
                info_conversion['metodo'] = 'int16_to_uint16_cast'
                
        elif np.issubdtype(imagen_2d.dtype, np.floating):
            # Caso Flotante: CRÍTICO usar escala global
            if info_global and info_global['max_global'] > 0:
                max_g = info_global['max_global']
                min_g = info_global['min_global']
                
                # Normalizar usando el rango global al rango 0-65535
                rango_global = max_g - min_g
                if rango_global == 0:
                    imagen_uint16 = np.zeros_like(imagen_2d, dtype=np.uint16)
                else:
                    norm = (imagen_2d - min_g) / rango_global
                    imagen_uint16 = (norm * 65535).astype(np.uint16)
                    
                info_conversion['metodo'] = f'float_global_scale_min{min_g}_max{max_g}'
            else:
                # Fallback peligroso (local scaling) - evitar si es posible
                print("    ⚠️ ADVERTENCIA: Escalado local en imagen flotante (falta info global)")
                img_min = np.min(imagen_2d)
                img_max = np.max(imagen_2d)
                if img_max > img_min:
                    imagen_uint16 = ((imagen_2d - img_min) / (img_max - img_min) * 65535).astype(np.uint16)
                else:
                    imagen_uint16 = imagen_2d.astype(np.uint16)
                info_conversion['metodo'] = 'float_local_scale_WARNING'
                
        else:
            # Otros tipos (int32, etc)
            # Si cabe en 16 bits, hacer cast. Si no, escalar globalmente.
            max_val = info_global['max_global'] if info_global else np.max(imagen_2d)
            if max_val <= 65535 and (info_global['min_global'] if info_global else np.min(imagen_2d)) >= 0:
                imagen_uint16 = imagen_2d.astype(np.uint16)
                info_conversion['metodo'] = 'safe_cast_to_uint16'
            else:
                # Necesita escalado
                if info_global:
                    max_g = info_global['max_global']
                    min_g = info_global['min_global']
                    rango = max_g - min_g
                    if rango > 0:
                        imagen_uint16 = ((imagen_2d - min_g) / rango * 65535).astype(np.uint16)
                        info_conversion['metodo'] = 'large_int_global_scale'
                    else:
                         imagen_uint16 = np.zeros_like(imagen_2d, dtype=np.uint16)
                else:
                    imagen_uint16 = imagen_2d.astype(np.uint16)
                    info_conversion['metodo'] = 'unsafe_cast_WARNING'

        info_conversion.update({
            'shape_final': imagen_uint16.shape,
            'min_final': float(np.min(imagen_uint16)),
            'max_final': float(np.max(imagen_uint16)),
            'dtype_final': str(imagen_uint16.dtype)
        })
        
        return imagen_uint16, info_conversion

    def extraer_te_desde_dicom(self, dicom_data) -> Optional[float]:
        """
        Extrae el valor de TE desde los metadatos DICOM
        
        Args:
            dicom_data: Objeto pydicom con datos DICOM
            
        Returns:
            Valor de TE en microsegundos o None si no se encuentra
        """
        te_valor = None
        
        try:
            if hasattr(dicom_data, 'EchoTime'):
                te_valor = float(dicom_data.EchoTime) * 1000  # Convertir de ms a µs
                print(f"    ✅ TE extraído del DICOM: {te_valor:.1f} µs")
            elif hasattr(dicom_data, 'RepetitionTime'):
                # Algunos DICOM tienen TR en lugar de TE
                te_valor = float(dicom_data.RepetitionTime) * 1000
                print(f"    ℹ️ Usando TR como TE: {te_valor:.1f} µs")
            else:
                print(f"    ⚠️ No se encontró TE/TR en metadatos DICOM")
        except Exception as e:
            print(f"    ❌ Error extrayendo TE del DICOM: {e}")
        
        return te_valor

    def convertir_dicom_a_png(self, archivo_dicom: Path, conservar_metadatos: bool = True, info_global: dict = None) -> Optional[Path]:
        """
        Convierte un archivo DICOM a PNG manteniendo propiedades 16-bit
        
        Args:
            archivo_dicom: Ruta al archivo DICOM
            conservar_metadatos: Si guardar metadatos en archivo JSON
            info_global: Información de rango global para escalado
            
        Returns:
            Ruta del archivo PNG generado o None si falla
        """
        if not DICOM_DISPONIBLE:
            print(f"❌ pydicom no disponible para convertir {archivo_dicom.name}")
            return None
        
        try:
            print(f"🔄 Procesando: {archivo_dicom.name}")
            
            # Leer archivo DICOM
            dicom_data = pydicom.dcmread(str(archivo_dicom))
            
            if not hasattr(dicom_data, 'pixel_array'):
                print(f"    ❌ DICOM no contiene pixel_array: {archivo_dicom.name}")
                return None
            
            # Obtener imagen
            imagen_original = dicom_data.pixel_array
            
            # Preparar imagen para PNG usando info_global
            imagen_png, info_conversion = self.preparar_imagen_16bit_para_png(imagen_original, info_global)
            
            # Generar nombre de archivo PNG (conservar nombre original)
            nombre_base = archivo_dicom.stem
            archivo_png = self.carpeta_destino / f"{nombre_base}.png"
            
            # Guardar como PNG usando la función mejorada
            success = self.save_as_png(imagen_png, str(archivo_png))
            
            if success:
                # Validar que la conversión sea correcta
                if self.validar_conversion_png(archivo_png):
                    print(f"    ✅ PNG generado y validado exitosamente: {archivo_png.name}")
                    
                    # Guardar metadatos si se solicita
                    if conservar_metadatos:
                        self.guardar_metadatos_dicom(archivo_dicom, dicom_data, info_conversion)
                    
                    return archivo_png
                else:
                    print(f"    ⚠️ PNG generado pero falló la validación: {archivo_png.name}")
                    return None
            else:
                print(f"    ❌ Error guardando PNG: {archivo_png}")
                return None
                
        except Exception as e:
            print(f"    ❌ Error procesando {archivo_dicom.name}: {str(e)}")
            return None

    def guardar_metadatos_dicom(self, archivo_dicom: Path, dicom_data, info_conversion: dict):
        """
        Guarda metadatos DICOM relevantes en archivo JSON
        
        Args:
            archivo_dicom: Archivo DICOM original
            dicom_data: Datos DICOM parseados
            info_conversion: Información de la conversión
        """
        try:
            import json
            
            metadatos = {
                'archivo_original': archivo_dicom.name,
                'conversion_info': info_conversion,
                'dicom_metadata': {}
            }
            
            # Extraer metadatos relevantes
            campos_relevantes = [
                'PatientName', 'StudyDescription', 'SeriesDescription',
                'EchoTime', 'RepetitionTime', 'PixelSpacing', 'SliceThickness',
                'Rows', 'Columns', 'BitsAllocated', 'BitsStored', 'HighBit'
            ]
            
            for campo in campos_relevantes:
                if hasattr(dicom_data, campo):
                    valor = getattr(dicom_data, campo)
                    # Convertir tipos no serializables
                    if hasattr(valor, 'value'):
                        valor = valor.value
                    metadatos['dicom_metadata'][campo] = str(valor)
            
            # Extraer TE
            te_valor = self.extraer_te_desde_dicom(dicom_data)
            if te_valor:
                metadatos['te_microsegundos'] = te_valor
            
            # Guardar archivo JSON
            archivo_json = self.carpeta_destino / f"{archivo_dicom.stem}_metadata.json"
            with open(archivo_json, 'w', encoding='utf-8') as f:
                json.dump(metadatos, f, indent=2, ensure_ascii=False)
            
            print(f"    📄 Metadatos guardados: {archivo_json.name}")
            
        except Exception as e:
            print(f"    ⚠️ Error guardando metadatos: {e}")

    def convertir_carpeta_completa(self, conservar_metadatos: bool = True) -> List[Path]:
        """
        Convierte todos los archivos DICOM de la carpeta a PNG
        
        Args:
            conservar_metadatos: Si guardar metadatos DICOM
            
        Returns:
            Lista de archivos PNG generados
        """
        # Buscar archivos DICOM
        extensiones_dicom = ['*.dcm', '*.dicom', '*.DCM', '*.DICOM']
        archivos_dicom = []
        
        for ext in extensiones_dicom:
            archivos_dicom.extend(list(self.carpeta_origen.glob(ext)))
        
        if not archivos_dicom:
            print(f"❌ No se encontraron archivos DICOM en: {self.carpeta_origen}")
            return []
        
        print(f"📋 Encontrados {len(archivos_dicom)} archivos DICOM")
        
        # PASO 1: Analizar rango global para escalado correcto
        print(f"🚀 Paso 1/2: Analizando rango global para consistencia...")
        info_global = self.analizar_rango_global(archivos_dicom)
        
        print(f"🚀 Paso 2/2: Iniciando conversión DICOM → PNG...")
        
        archivos_png_generados = []
        errores = 0
        
        for archivo_dicom in sorted(archivos_dicom):
            # Pasar info_global a la conversión
            archivo_png = self.convertir_dicom_a_png(archivo_dicom, conservar_metadatos, info_global)
            if archivo_png:
                archivos_png_generados.append(archivo_png)
            else:
                errores += 1
        
        m_png = {str(p).lower(): p for p in archivos_png_generados if hasattr(p, 'suffix') and p.suffix.lower() == '.png'}
        archivos_unicos = list(m_png.values())
        json_esperados = [self.carpeta_destino / f"{p.stem}_metadata.json" for p in archivos_unicos]
        json_count = sum(1 for j in json_esperados if j.exists())

        print(f"\n📊 RESUMEN DE CONVERSIÓN:")
        print(f"   ✅ Exitosos: {len(archivos_unicos)}")
        print(f"   📄 Metadatos JSON: {json_count}")
        print(f"   ❌ Errores: {errores}")
        print(f"   📁 Archivos PNG en: {self.carpeta_destino}")
        
        return archivos_unicos

def verificar_tipo_archivos(carpeta: str) -> Tuple[bool, bool, int, int]:
    """
    Verifica qué tipos de archivos hay en la carpeta
    
    Args:
        carpeta: Ruta de la carpeta a verificar
        
    Returns:
        Tuple: (tiene_png, tiene_dicom, count_png, count_dicom)
    """
    carpeta_path = Path(carpeta)
    
    if not carpeta_path.exists():
        return False, False, 0, 0
    
    # Buscar PNG
    archivos_png = list(carpeta_path.glob("*.png"))
    archivos_png.extend(list(carpeta_path.glob("*.PNG")))
    
    # Buscar DICOM
    extensiones_dicom = ['*.dcm', '*.dicom', '*.DCM', '*.DICOM']
    archivos_dicom = []
    for ext in extensiones_dicom:
        archivos_dicom.extend(list(carpeta_path.glob(ext)))
    
    tiene_png = len(archivos_png) > 0
    tiene_dicom = len(archivos_dicom) > 0
    
    return tiene_png, tiene_dicom, len(archivos_png), len(archivos_dicom)



def convertir_dicom_rapido(carpeta_origen: str, carpeta_destino: str = None) -> str:
    """
    Función de conveniencia para conversión rápida DICOM → PNG
    
    Args:
        carpeta_origen: Carpeta con archivos DICOM
        carpeta_destino: Carpeta destino (opcional)
        
    Returns:
        Ruta de la carpeta con archivos PNG
    """
    convertidor = ConvertidorDICOM(carpeta_origen, carpeta_destino)
    archivos_generados = convertidor.convertir_carpeta_completa()
    
    if archivos_generados:
        print(f"🎉 Conversión completada: {len(archivos_generados)} archivos PNG")
        return str(convertidor.carpeta_destino)
    else:
        raise ValueError("No se pudieron convertir archivos DICOM")

# Función principal para testing
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) != 2:
        print("Uso: python dicom_converter.py <carpeta_dicom>")
        sys.exit(1)
    
    carpeta = sys.argv[1]
    try:
        carpeta_png = convertir_dicom_rapido(carpeta)
        print(f"✅ Archivos PNG disponibles en: {carpeta_png}")
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)
