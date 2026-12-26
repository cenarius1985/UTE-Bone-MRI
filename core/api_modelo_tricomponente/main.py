import sys
import os
import pandas as pd
from pathlib import Path
import matplotlib.pyplot as plt

# Configurar ruta para importar las clases
notebook_dir = os.getcwd()
base_dir = os.path.abspath(os.path.join(notebook_dir, 'src'))
sys.path.append(base_dir)

from roi_selector import seleccionar_multiples_rois, cargar_imagen
from visualizarRoi import VisualizadorROI
from roi_utils import (visualizar_roi_seleccionada, visualizar_multiple_rois_seleccionadas, 
                      validar_roi_en_imagen, ajustar_roi_automaticamente)
from dicom_converter import verificar_tipo_archivos, convertir_dicom_rapido
from alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion
import cv2
import numpy as np
import shutil

def obtener_lista_imagenes(carpeta_imagenes):
    """Obtener lista de archivos de imagen PNG en la carpeta"""
    carpeta = Path(carpeta_imagenes)
    if not carpeta.exists():
        print(f"❌ Error: La carpeta {carpeta_imagenes} no existe")
        return []
    
    # Buscar archivos PNG
    archivos_png = list(carpeta.glob("*.png"))
    archivos_png.extend(list(carpeta.glob("*.PNG")))
    
    if archivos_png:
        print(f"📁 Encontradas {len(archivos_png)} imágenes PNG en {carpeta_imagenes}")
        return sorted(archivos_png)
    else:
        print(f"⚠️ No se encontraron archivos PNG en {carpeta_imagenes}")
        return []

def detectar_y_mostrar_tipos_archivo(carpeta_imagenes):
    """Detecta y muestra los tipos de archivo disponibles en la carpeta"""
    tiene_png, tiene_dicom, count_png, count_dicom = verificar_tipo_archivos(carpeta_imagenes)
    
    print(f"\n📋 ANÁLISIS DE ARCHIVOS EN: {carpeta_imagenes}")
    print("=" * 50)
    
    if tiene_png:
        print(f"✅ Archivos PNG encontrados: {count_png}")
    else:
        print(f"❌ No se encontraron archivos PNG")
    
    if tiene_dicom:
        print(f"✅ Archivos DICOM encontrados: {count_dicom}")
    else:
        print(f"❌ No se encontraron archivos DICOM")
    
    return tiene_png, tiene_dicom, count_png, count_dicom

def seleccionar_tipo_tejido():
    """Permite al usuario seleccionar el tipo de tejido a analizar"""
    tipos_disponibles = {
        '1': 'cortical',
        '2': 'medula', 
        '3': 'tejido',
        '4': 'grasa'
    }
    
    print("\n🏥 SELECCIÓN DE TIPO DE TEJIDO")
    print("=" * 40)
    for key, value in tipos_disponibles.items():
        print(f"{key}. {value.capitalize()}")
    
    while True:
        seleccion = input("\n👉 Selecciona el tipo de tejido (1-4): ").strip()
        if seleccion in tipos_disponibles:
            tipo_seleccionado = tipos_disponibles[seleccion]
            print(f"✅ Tipo de tejido seleccionado: {tipo_seleccionado}")
            return tipo_seleccionado
        else:
            print("❌ Selección inválida. Por favor ingresa un número del 1 al 4.")

def seleccionar_carpeta_imagenes():
    """Permite al usuario ingresar la ruta de la carpeta de imágenes"""
    print("\n📁 SELECCIÓN DE CARPETA DE IMÁGENES")
    print("=" * 40)
    print("Ingresa la ruta completa o relativa de la carpeta que contiene las imágenes")
    print("Formatos soportados: PNG y DICOM (.dcm)")
    print("Ejemplos:")
    print("  - CS/Cortical")
    print("  - C:/ruta/completa/a/imagenes")
    print("  - ../otra_carpeta/imagenes")
    
    while True:
        carpeta_input = input("\n👉 Ruta de la carpeta: ").strip()
        
        if not carpeta_input:
            print("❌ Por favor ingresa una ruta válida.")
            continue
            
        carpeta_path = Path(carpeta_input)
        
        if carpeta_path.exists() and carpeta_path.is_dir():
            # Verificar tipos de archivos disponibles
            tiene_png, tiene_dicom, count_png, count_dicom = detectar_y_mostrar_tipos_archivo(carpeta_input)
            
            if tiene_png or tiene_dicom:
                print(f"✅ Carpeta válida: {carpeta_path.absolute()}")
                return str(carpeta_path), tiene_png, tiene_dicom, count_png, count_dicom
            else:
                print(f"⚠️ La carpeta existe pero no contiene archivos PNG ni DICOM")
                continuar = input("¿Deseas continuar de todas formas? (s/n): ").strip().lower()
                if continuar in ['s', 'si', 'sí', 'y', 'yes']:
                    return str(carpeta_path), False, False, 0, 0
        else:
            print(f"❌ La carpeta '{carpeta_input}' no existe o no es una carpeta válida")
            print("💡 Verifica la ruta e intenta nuevamente")

def obtener_roi_interactiva(carpeta_imagenes, tipo_tejido='cortical'):
    """Obtener ROI usando el selector interactivo. Para cortical: tejido+medula+ruido. Otros: tejido+ruido."""
    print("\n🎯 SELECCIÓN INTERACTIVA DE ROI")
    print("=" * 40)
    
    # Obtener lista de imágenes
    archivos_imagenes = obtener_lista_imagenes(carpeta_imagenes)
    
    if not archivos_imagenes:
        return None, None, None, None, None, None
    
    es_cortical = tipo_tejido and tipo_tejido.lower() == 'cortical'
    
    if es_cortical:
        # Cortical: 3 ROIs (TEJIDO + MEDULA + RUIDO)
        print("🖱️ Abriendo selector interactivo de ROI...")
        print("📋 Seleccionarás 3 ROIs en este orden:")
        print("   1. TEJIDO (Hueso Cortical)")
        print("   2. MEDULA (Referencia para Prior T2 largo)")
        print("   3. RUIDO (Fondo)")
        
        nombres_rois = ["TEJIDO", "MEDULA", "RUIDO"]
        rois_seleccionadas = seleccionar_multiples_rois([str(f) for f in archivos_imagenes], nombres_rois)
        
        if len(rois_seleccionadas) != 3:
            print("❌ No se seleccionaron todas las ROIs requeridas.")
            return None, None, None, None, None, None
        
        obtener_roi_interactiva._ultima_seleccion = rois_seleccionadas
        
        roi_tejido = next((roi for roi in rois_seleccionadas if roi['nombre'] == 'TEJIDO'), None)
        roi_ruido = next((roi for roi in rois_seleccionadas if roi['nombre'] == 'RUIDO'), None)
        roi_medula = next((roi for roi in rois_seleccionadas if roi['nombre'] == 'MEDULA'), None)
        
        if not roi_tejido or not roi_ruido or not roi_medula:
            print("❌ Error al identificar las ROIs.")
            return None, None, None, None, None, None
        
        def extraer_roi_info(roi):
            if 'coordenadas_circulares' in roi:
                cx, cy, r = roi['coordenadas_circulares']
            else:
                x_min, y_min, x_max, y_max = roi['coordenadas']
                cx = (x_min + x_max) // 2
                cy = (y_min + y_max) // 2
                r = min((x_max - x_min), (y_max - y_min)) // 4
            return (cx, cy), r

        centro_tejido, radio_tejido = extraer_roi_info(roi_tejido)
        centro_ruido, radio_ruido = extraer_roi_info(roi_ruido)
        centro_medula, radio_medula = extraer_roi_info(roi_medula)
        
        print(f"✅ ROIs procesadas:")
        print(f"   🎯 Tejido: centro={centro_tejido}, radio={radio_tejido}")
        print(f"   🔇 Ruido: centro={centro_ruido}, radio={radio_ruido}")
        print(f"   🦴 Médula: centro={centro_medula}, radio={radio_medula}")
        
        return centro_tejido, centro_ruido, centro_medula, radio_tejido, radio_ruido, radio_medula
    else:
        # No cortical: 2 ROIs (TEJIDO + RUIDO) — sin médula
        print("🖱️ Abriendo selector interactivo de ROI...")
        print("📋 Seleccionarás 2 ROIs en este orden:")
        print(f"   1. TEJIDO ({tipo_tejido.title()})")
        print("   2. RUIDO (Fondo)")
        
        nombres_rois = ["TEJIDO", "RUIDO"]
        rois_seleccionadas = seleccionar_multiples_rois([str(f) for f in archivos_imagenes], nombres_rois)
        
        if len(rois_seleccionadas) != 2:
            print("❌ No se seleccionaron todas las ROIs requeridas.")
            return None, None, None, None, None, None
        
        obtener_roi_interactiva._ultima_seleccion = rois_seleccionadas
        
        roi_tejido = next((roi for roi in rois_seleccionadas if roi['nombre'] == 'TEJIDO'), None)
        roi_ruido = next((roi for roi in rois_seleccionadas if roi['nombre'] == 'RUIDO'), None)
        
        if not roi_tejido or not roi_ruido:
            print("❌ Error al identificar las ROIs.")
            return None, None, None, None, None, None
        
        def extraer_roi_info(roi):
            if 'coordenadas_circulares' in roi:
                cx, cy, r = roi['coordenadas_circulares']
            else:
                x_min, y_min, x_max, y_max = roi['coordenadas']
                cx = (x_min + x_max) // 2
                cy = (y_min + y_max) // 2
                r = min((x_max - x_min), (y_max - y_min)) // 4
            return (cx, cy), r

        centro_tejido, radio_tejido = extraer_roi_info(roi_tejido)
        centro_ruido, radio_ruido = extraer_roi_info(roi_ruido)
        
        print(f"✅ ROIs procesadas:")
        print(f"   🎯 Tejido: centro={centro_tejido}, radio={radio_tejido}")
        print(f"   🔇 Ruido: centro={centro_ruido}, radio={radio_ruido}")
        
        # Retornar None para medula
        return centro_tejido, centro_ruido, None, radio_tejido, radio_ruido, None

# =============================================================================
# PROCESO PRINCIPAL
# =============================================================================

print("🚀 SISTEMA DE ANÁLISIS T2* CON SELECTOR ROI INTERACTIVO")
print("=" * 60)

# 1. Selección de carpeta de imágenes
carpeta_imagenes, tiene_png, tiene_dicom, count_png, count_dicom = seleccionar_carpeta_imagenes()

# 2. Manejar conversión DICOM si es necesario
carpeta_procesamiento = carpeta_imagenes  # Por defecto usar la carpeta original

if tiene_dicom and not tiene_png:
    # Solo hay DICOM, convertir automáticamente
    print("\n🔄 CONVERSIÓN AUTOMÁTICA DICOM → PNG")
    print("=" * 40)
    print("📋 Solo se encontraron archivos DICOM. Convirtiendo a PNG...")
    
    try:
        carpeta_procesamiento = convertir_dicom_rapido(carpeta_imagenes)
        print(f"✅ Conversión completada. Usando carpeta: {carpeta_procesamiento}")
    except Exception as e:
        print(f"❌ Error en conversión DICOM: {e}")
        print("💡 Verifica que pydicom esté instalado: pip install pydicom")
        sys.exit(1)

elif tiene_dicom and tiene_png:
    # Ambos tipos disponibles, preguntar al usuario
    print(f"\n📋 TIPOS DE ARCHIVO DETECTADOS:")
    print(f"   📊 PNG: {count_png} archivos")
    print(f"   🏥 DICOM: {count_dicom} archivos")
    
    print("\n🤔 ¿Qué tipo de archivo deseas procesar?")
    print("1. PNG (usar archivos existentes)")
    print("2. DICOM (convertir a PNG primero)")
    
    while True:
        seleccion = input("👉 Selecciona opción (1-2): ").strip()
        if seleccion == "1":
            print("✅ Usando archivos PNG existentes")
            break
        elif seleccion == "2":
            print("🔄 Convirtiendo archivos DICOM a PNG...")
            try:
                carpeta_procesamiento = convertir_dicom_rapido(carpeta_imagenes)
                print(f"✅ Conversión completada. Usando carpeta: {carpeta_procesamiento}")
                break
            except Exception as e:
                print(f"❌ Error en conversión DICOM: {e}")
                print("💡 Verifica que pydicom esté instalado: pip install pydicom")
                continuar = input("¿Deseas usar archivos PNG en su lugar? (s/n): ").strip().lower()
                if continuar in ['s', 'si', 'sí', 'y', 'yes']:
                    break
                else:
                    sys.exit(1)
        else:
            print("❌ Selección inválida. Por favor ingresa 1 o 2.")

elif not tiene_png and not tiene_dicom:
    print("❌ No se encontraron archivos PNG ni DICOM para procesar")
    sys.exit(1)
else:
    # Solo hay PNG
    print("✅ Procesando archivos PNG existentes")

# (La separación agua/grasa vía hmrGC fue eliminada a petición del usuario para simplificar el pipeline) (OPCIONAL)
print("\n🔄 ALINEACIÓN DE IMÁGENES")
print("=" * 60)
print("📋 La alineación corrige movimientos entre las imágenes de la serie")
print("   Recomendado si hubo movimiento del paciente durante la adquisición")

# Verificar si ya existen imágenes alineadas
carpeta_procesamiento_path = Path(carpeta_procesamiento).resolve()
carpeta_alineadas_potencial = carpeta_procesamiento_path.parent / "magnitude_alineadas"
usar_existentes = False

# Verificar existencia de carpeta y archivos PNG (mayúsculas o minúsculas)
tiene_archivos_alineados = False
if carpeta_alineadas_potencial.exists():
    archivos_alineados = list(carpeta_alineadas_potencial.glob("*.png")) + list(carpeta_alineadas_potencial.glob("*.PNG"))
    if archivos_alineados:
        tiene_archivos_alineados = True

if tiene_archivos_alineados:
    print(f"\n✨ Se encontraron imágenes previamente alineadas en:")
    print(f"   {carpeta_alineadas_potencial}")
    
    resp_existentes = input("🤔 ¿Deseas usar estas imágenes alineadas existentes? (s/n): ").strip().lower()
    if resp_existentes in ['s', 'si', 'sí', 'y', 'yes']:
        carpeta_procesamiento = str(carpeta_alineadas_potencial)
        usar_existentes = True
        alinear = 'n'
        print(f"✅ Seleccionado: Usar imágenes alineadas existentes.")
    else:
        print("⏩ Se ignorarán las imágenes existentes. Podrás realizar una nueva alineación.")
        usar_existentes = False
        alinear = input("\n🤔 ¿Deseas alinear las imágenes antes de procesar? (s/n): ").strip().lower()
else:
    alinear = input("\n🤔 ¿Deseas alinear las imágenes antes de procesar? (s/n): ").strip().lower()

if alinear in ['s', 'si', 'sí', 'y', 'yes']:
    try:
        # Cargar imágenes de la carpeta de procesamiento
        archivos_png = sorted(list(Path(carpeta_procesamiento).glob("*.png")))
        
        if len(archivos_png) < 2:
            print("⚠️ Solo hay una imagen, no se requiere alineación")
        else:
            print(f"\n📸 Cargando {len(archivos_png)} imágenes...")
            imagenes = []
            for archivo in archivos_png:
                img = cv2.imread(str(archivo), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    imagenes.append(img)
            
            print(f"✅ {len(imagenes)} imágenes cargadas")
            
            # Alinear serie
            print(f"\n🔄 Alineando serie de imágenes (método ECC)...")
            print(f"   ⏳ Esto puede tardar unos segundos...")
            
            # Configurar alineación
            config_alineacion = ConfiguracionAlineacion(
                metodo='ecc',
                mostrar_metricas=True
            )
            alineador = AlineadorImagenes(config_alineacion)
            
            imagenes_alineadas, metricas = alineador.alinear_serie(
                imagenes,
                verbose=True
            )
            
            # Crear carpeta para imágenes alineadas
            carpeta_alineadas = Path(carpeta_procesamiento).parent / "magnitude_alineadas"
            
            # Limpiar carpeta si existe para evitar residuos de ejecuciones anteriores
            if carpeta_alineadas.exists():
                print(f"🧹 Limpiando carpeta de alineación existente: {carpeta_alineadas}")
                shutil.rmtree(carpeta_alineadas)
            
            carpeta_alineadas.mkdir(exist_ok=True)
            
            # Guardar imágenes alineadas
            print(f"\n💾 Guardando imágenes alineadas en: {carpeta_alineadas}")
            for img_alineada, archivo_original in zip(imagenes_alineadas, archivos_png):
                nombre_salida = carpeta_alineadas / archivo_original.name
                cv2.imwrite(str(nombre_salida), img_alineada)
            
            print(f"✅ {len(imagenes_alineadas)} imágenes alineadas guardadas")
            
            # Mostrar métricas
            if metricas.get('alineadas'):
                print(f"\n📊 MÉTRICAS DE ALINEACIÓN:")
                print(f"   Desplazamiento promedio: {metricas.get('desplazamiento_promedio', 0):.2f} px")
                print(f"   Desplazamiento máximo: {metricas.get('desplazamiento_max', 0):.2f} px")
                print(f"   Desplazamiento mínimo: {metricas.get('desplazamiento_min', 0):.2f} px")
            
            # ACTUALIZAR carpeta de procesamiento a la alineada
            carpeta_procesamiento = str(carpeta_alineadas)
            print(f"\n✅ Carpeta de procesamiento actualizada a: {carpeta_procesamiento}")
            print(f"   Todas las operaciones siguientes usarán las imágenes ALINEADAS")
    
    except Exception as e:
        print(f"⚠️ Error durante alineación: {e}")
        print(f"   Continuando sin alineación, usando carpeta original")
        import traceback
        traceback.print_exc()
else:
    if usar_existentes:
        print("\n⏩ Continuando con las imágenes alineadas seleccionadas.")
    else:
        print("⏩ Omitiendo alineación de imágenes. Usando imágenes originales.")

# 3. Selección de tipo de tejido
tipo_tejido = seleccionar_tipo_tejido()

# 4. Selección interactiva de ROI (condicional según tipo de tejido)
resultado_interactivo = obtener_roi_interactiva(carpeta_procesamiento, tipo_tejido=tipo_tejido)

if resultado_interactivo[0] is None:
    print("❌ Error en selección interactiva de ROI. No se puede continuar sin ROI.")
    exit(1)
else:
    pos_tejido, pos_ruido, pos_medula, radio_tejido, radio_ruido, radio_medula = resultado_interactivo
# =============================================================================
# FASE 2: VALIDACIÓN Y VISUALIZACIÓN DE ROI
# =============================================================================

# Validar que las ROIs estén dentro de los límites de la imagen
archivos_imagenes = obtener_lista_imagenes(carpeta_procesamiento)
if archivos_imagenes:
    # Cargar primera imagen para validación
    primera_imagen = cargar_imagen(archivos_imagenes[0])
    if primera_imagen is not None:
        print(f"\n🔍 VALIDANDO ROI...")
        validacion = validar_roi_en_imagen(primera_imagen.shape, pos_tejido, pos_ruido, 
                                         radio_tejido, radio_ruido)
        
        if not validacion['valida']:
            print("⚠️ ROI fuera de límites. Ajustando automáticamente...")
            for error in validacion['errores']:
                print(f"   ❌ {error}")
            
            pos_tejido, pos_ruido, radio_tejido, radio_ruido = ajustar_roi_automaticamente(
                primera_imagen.shape, pos_tejido, pos_ruido, radio_tejido, radio_ruido
            )
            print(f"   ✅ ROI ajustada: Tejido=({pos_tejido[0]}, {pos_tejido[1]}, R={radio_tejido})")
            print(f"   ✅ ROI ajustada: Ruido=({pos_ruido[0]}, {pos_ruido[1]}, R={radio_ruido})")
        
        if validacion['advertencias']:
            for advertencia in validacion['advertencias']:
                print(f"   ⚠️ {advertencia}")
        
        # Mostrar vista previa de la ROI
        print(f"\n👁️ Mostrando vista previa de ROI...")
        
        # Mostrar vista mejorada con datos de selección interactiva
        if hasattr(obtener_roi_interactiva, '_ultima_seleccion'):
            try:
                # Crear datos para visualización múltiple
                rois_data = []
                for roi_info in obtener_roi_interactiva._ultima_seleccion:
                    nombre = roi_info['nombre']
                    
                    # Asignar centro y radio correctos según el nombre
                    if nombre == 'TEJIDO':
                        centro_calc = pos_tejido
                        radio_calc = radio_tejido
                    elif nombre == 'RUIDO':
                        centro_calc = pos_ruido
                        radio_calc = radio_ruido
                    elif nombre == 'MEDULA':
                        centro_calc = pos_medula
                        radio_calc = radio_medula
                    else:
                        centro_calc = None
                        radio_calc = None

                    poligono = roi_info.get('coordenadas_libres') if roi_info.get('tipo') == 'libre' else None
                    
                    rois_data.append({
                        'nombre': nombre,
                        'rectangulo': roi_info.get('coordenadas'),
                        'centro': centro_calc,
                        'radio': radio_calc,
                        'poligono': poligono
                    })
                
                visualizar_multiple_rois_seleccionadas(
                    archivos_imagenes[0], rois_data,
                    titulo="Vista Previa: ROIs Seleccionadas vs Círculos Calculados"
                )
            except Exception as e:
                print(f"⚠️ Error en visualización avanzada: {e}")
                # Fallback a visualización estándar
                visualizar_roi_seleccionada(
                    archivos_imagenes[0], pos_tejido, pos_ruido, 
                    radio_tejido, radio_ruido, 
                    titulo="Vista Previa ROI Seleccionada"
                )
        else:
            # Visualización estándar
            visualizar_roi_seleccionada(
                archivos_imagenes[0], pos_tejido, pos_ruido, 
                radio_tejido, radio_ruido, 
                titulo="Vista Previa ROI Seleccionada"
            )

# =============================================================================
# FASE 3: EXTRACCIÓN DE ROI
# =============================================================================

from extraerRoi import extraer_roi_rapido

print(f"\n📊 CONFIGURACIÓN FINAL:")
print(f"   📁 Carpeta original: {carpeta_imagenes}")
if carpeta_procesamiento != carpeta_imagenes:
    print(f"   🔄 Carpeta procesamiento: {carpeta_procesamiento}")
print(f"   🏥 Tipo de tejido: {tipo_tejido}")
print(f"   🎯 ROI tejido: {pos_tejido}, radio={radio_tejido}")
print(f"   🔇 ROI ruido: {pos_ruido}, radio={radio_ruido}")
if pos_medula is not None:
    print(f"   🦴 ROI médula: {pos_medula}, radio={radio_medula}")
else:
    print(f"   ℹ️ Médula: No aplica para {tipo_tejido}")

# Generar archivo de salida
# Si estamos usando salida de hmrGC (water-only), guardar los resultados allí
if "salida_hmrgc" in carpeta_procesamiento:
    archivo_salida = os.path.join(carpeta_procesamiento, f'Resultados_{tipo_tejido}_water_only.xlsx')
    print(f"   💧 Modo hmrGC detectado: Salida configurada en {os.path.dirname(archivo_salida)}")
else:
    # Comportamiento estándar: guardar en la carpeta de imágenes original
    archivo_salida = os.path.join(carpeta_imagenes, f'Resultados_{tipo_tejido}_cs_16.xlsx')

try:   
    print("\n🚀 Iniciando extracción de ROI...")
    # Incorporar polígonos libres si la selección interactiva los contiene
    poligono_tejido = None
    poligono_ruido = None
    poligono_medula = None
    
    if hasattr(obtener_roi_interactiva, '_ultima_seleccion'):
        roi_tejido_info = next((roi for roi in obtener_roi_interactiva._ultima_seleccion if roi['nombre'] == 'TEJIDO'), None)
        roi_ruido_info = next((roi for roi in obtener_roi_interactiva._ultima_seleccion if roi['nombre'] == 'RUIDO'), None)
        roi_medula_info = next((roi for roi in obtener_roi_interactiva._ultima_seleccion if roi['nombre'] == 'MEDULA'), None) if pos_medula is not None else None
        
        if roi_tejido_info and roi_tejido_info.get('tipo') == 'libre':
            poligono_tejido = roi_tejido_info.get('coordenadas_libres')
        if roi_ruido_info and roi_ruido_info.get('tipo') == 'libre':
            poligono_ruido = roi_ruido_info.get('coordenadas_libres')
        if roi_medula_info and roi_medula_info.get('tipo') == 'libre':
            poligono_medula = roi_medula_info.get('coordenadas_libres')

    archivo_generado = extraer_roi_rapido(
        carpeta_imagenes=carpeta_procesamiento,  # Usar carpeta con PNGs
        archivo_salida=archivo_salida,
        tipo_tejido=tipo_tejido,
        radio_tejido=radio_tejido,
        radio_ruido=radio_ruido,
        radio_medula=radio_medula if radio_medula else 30, # Default si no hay medula
        pos_tejido=pos_tejido,
        pos_ruido=pos_ruido,
        pos_medula=pos_medula,
        poligono_tejido=poligono_tejido,
        poligono_ruido=poligono_ruido,
        poligono_medula=poligono_medula
    )
    
    print(f"\n🎉 ¡Extracción completada exitosamente!")
    print(f"📄 Archivo Excel generado: {archivo_generado}")
    
    # Verificar que el archivo se creó
    if Path(archivo_generado).exists():
        size_mb = Path(archivo_generado).stat().st_size / (1024*1024)
        print(f"   📏 Tamaño: {size_mb:.2f} MB")
    
    # =============================================================================
    # FASE 4: ANÁLISIS T2*
    # =============================================================================
    
    from relajacionTransversalTri import RelajacionTransversal, analizar_t2_rapido
    
    print("\n🚀 INICIANDO ANÁLISIS T2* AUTOMÁTICO")
    print("=" * 50)
    
    es_cortical = tipo_tejido and tipo_tejido.lower() == 'cortical'
    usar_mle_rician = True
    
    # Configuración personalizada base
    configuracion_personalizada = {
        'delta_huber': 1.5,
        'figura_tamaño': (16, 8),
        'dpi': 150,
        'usar_mle_rician': usar_mle_rician
    }

    # --- CALCULO AUTOMÁTICO DE REFERENCIA (PRIOR) ---
    t2_ref_medula = None
    
    if pos_medula is not None or poligono_medula is not None:
        print("\n🦴 ANÁLISIS PREVIO: Estimación de T2 en Médula (Referencia)")
        try:
            # Cargar datos recién generados
            df_datos = pd.read_excel(archivo_generado, sheet_name='Datos_T2_Star')
            
            if 'Promedio Medula' in df_datos.columns and 'TE' in df_datos.columns:
                # Extraer vectores
                TE_vec = df_datos['TE'].values
                M_medula = df_datos['Promedio Medula'].values
                
                # Ajuste Mono-Exponencial Rápido para la Médula
                print("   ⚙️ Ajustando modelo mono-exponencial a la ROI de Médula...")
                
                # Instancia temporal solo para cálculo
                # Se asigna datos_originales para que MLE acceda a STD Ruido
                analizador_temp = RelajacionTransversal()
                analizador_temp.datos_originales = df_datos
                res_medula = analizador_temp.ajustar_modelo_mle_mono(TE_vec, M_medula)
                
                if res_medula and res_medula['converged']:
                    t2_ref_medula = res_medula['T2']  # en µs
                    print(f"   ✅ T2 Médula calculado: {t2_ref_medula/1000.0:.2f} ms  ({t2_ref_medula:.1f} µs)")
                    print(f"   📊 Calidad ajuste (R²): {res_medula['R2']:.4f}")
                    
                    # Inyectar en la configuración para el análisis principal
                    configuracion_personalizada['t2_long_referencia'] = t2_ref_medula
                    print("   🔒 Este valor se usará para restringir el componente largo del Hueso Cortical.")
                else:
                    print("   ⚠️ No se pudo ajustar T2 de Médula. Se procederá sin referencia.")
            else:
                print("   ⚠️ No se encontraron datos de Médula en el archivo.")
        except Exception as e:
            print(f"   ❌ Error analizando médula: {e}")

    # Ejecutar análisis rápido (Hueso Cortical)
    analizador = analizar_t2_rapido(
        archivo_datos=archivo_generado,
        tipo_tejido=tipo_tejido,
        configuracion_personalizada=configuracion_personalizada,
        guardar_figura=True,
        mostrar_mle=usar_mle_rician
    )
    
    print(f"\n🎉 ¡Análisis T2* completado exitosamente!")
    print(" Resultados guardados en archivos de gráficos")
    
    # Mostrar resumen de resultados
    if analizador and hasattr(analizador, 'resultados'):
        print(f"\n📈 RESUMEN DE RESULTADOS:")
        print(f"   🎯 Tipo de tejido: {tipo_tejido}")
        print(f"   📋 Datos procesados: {archivo_generado}")
    
except Exception as e:
    print(f"❌ Error durante el proceso: {str(e)}")
    print("\n🛠️ Soluciones sugeridas:")
    print("1. Verifica que la carpeta de imágenes existe y contiene archivos PNG")
    print("2. Asegúrate de que tienes permisos de escritura en la carpeta")
    print("3. Verifica que las coordenadas ROI están dentro de los límites de la imagen")
    print("4. Revisa que los módulos necesarios están instalados")

print(f"\n✅ PROCESO COMPLETADO")
print("=" * 50)
