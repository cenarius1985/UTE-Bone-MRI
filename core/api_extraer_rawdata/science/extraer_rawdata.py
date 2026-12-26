# =============================================================================
# SINGLE SOURCE OF TRUTH — Extracción de Raw Data MRI
# =============================================================================
# Copia EXACTA del código científico original ubicado en:
#   core/api_reconstruccion_radial/radial-reconstruction/src/extraer_rawdata.py
#
# A partir de la creación de la API de Extracción de Raw Data, ESTA es la copia
# canónica. NO MODIFICAR la lógica científica (regla del proyecto): la capa API
# (app/services/extraction.py) la envuelve sin tocarla.
# =============================================================================

import os
import numpy as np
import twixtools
import glob
from datetime import datetime

def extract_rawdata_batch(folder_path, output_folder=None):
    """
    Extrae rawdata de todos los archivos .dat en una carpeta de forma automática

    Args:
        folder_path (str): Ruta a la carpeta que contiene los archivos .dat
        output_folder (str): Carpeta donde guardar los archivos extraídos (opcional)

    Returns:
        list: Lista de archivos procesados exitosamente
    """

    # Configurar carpeta de salida
    if output_folder is None:
        output_folder = os.path.join(folder_path, "extracted_rawdata")

    # Crear carpeta de salida si no existe
    os.makedirs(output_folder, exist_ok=True)

    # Buscar todos los archivos .dat en la carpeta
    dat_files = glob.glob(os.path.join(folder_path, "*.dat"))

    if not dat_files:
        print(f"No se encontraron archivos .dat en la carpeta: {folder_path}")
        return []

    print(f"Se encontraron {len(dat_files)} archivos .dat para procesar")
    print("-" * 60)

    processed_files = []
    failed_files = []

    # Procesar cada archivo .dat encontrado
    for file_path in dat_files:
        file_name = os.path.basename(file_path)
        print(f"\nProcesando archivo: {file_name}")

        try:
            # Cargar los datos con twixtools
            print(f"  Cargando archivo con twixtools...")
            twix_obj = twixtools.read_twix(file_path)

            # Verificar si se obtuvieron mediciones
            if not twix_obj:
                print(f"  ERROR: No se encontraron mediciones en {file_name}")
                failed_files.append(file_name)
                continue

            # Usar la última medición por defecto
            meas = twix_obj[-1]

            # Verificar si 'mdb' está presente en la medición
            if 'mdb' not in meas:
                print(f"  ERROR: La medición no contiene 'mdb' en {file_name}")
                failed_files.append(file_name)
                continue

            mdb_list = meas['mdb']
            print(f"  Número de elementos en mdb: {len(mdb_list)}")

            # Extraer datos de k-space
            k_data = []
            for i, mdb_item in enumerate(mdb_list):
                try:
                    data = mdb_item.data
                    if isinstance(data, np.ndarray):
                        k_data.append(data)
                    else:
                        print(f"  Elemento {i}: 'data' no es un ndarray.")
                except AttributeError as e:
                    print(f"  Elemento {i}: Error al acceder a 'data' - {e}")

            if not k_data:
                print(f"  ERROR: No se pudieron extraer datos de k-space de {file_name}")
                failed_files.append(file_name)
                continue

            # Verificar si todos los arrays tienen la misma forma
            shapes = [arr.shape for arr in k_data]
            unique_shapes = set(shapes)
            print(f"  Formas únicas encontradas: {unique_shapes}")

            if len(unique_shapes) > 1:
                print(f"  ERROR: Los datos de k-space tienen formas inconsistentes en {file_name}")
                failed_files.append(file_name)
                continue

            # Combinar los datos en un solo array
            k_space = np.stack(k_data)
            print(f"  Forma del k-space combinado: {k_space.shape}")

            # Transponer el array para obtener la forma deseada
            k_space = np.transpose(k_space, (2, 1, 0))
            print(f"  Dimensiones finales de raw_data: {k_space.shape}")

            # Generar nombre del archivo de salida
            base_name = os.path.splitext(file_name)[0]
            output_file = os.path.join(output_folder, f"{base_name}_kspace_data_Python.npy")

            # Guardar los datos en un archivo .npy (formato Python nativo)
            np.save(output_file, k_space)
            print(f"  ✓ Datos guardados en formato .npy: {os.path.basename(output_file)}")

            # Agregar a la lista de archivos procesados exitosamente
            processed_files.append({
                'original_file': file_name,
                'output_file': output_file,
                'shape': k_space.shape,
                'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            })

        except Exception as e:
            print(f"  ERROR al procesar {file_name}: {e}")
            failed_files.append(file_name)
            import traceback
            traceback.print_exc()

    # Resumen del procesamiento
    print("\n" + "="*60)
    print("RESUMEN DEL PROCESAMIENTO POR LOTES")
    print("="*60)
    print(f"Archivos procesados exitosamente: {len(processed_files)}")
    print(f"Archivos fallidos: {len(failed_files)}")
    print(f"Carpeta de salida: {output_folder}")

    if processed_files:
        print("\nArchivos extraídos exitosamente:")
        for file_info in processed_files:
            print(f"  - {file_info['original_file']} → {os.path.basename(file_info['output_file'])}")
            print(f"    Dimensiones: {file_info['shape']}")

    if failed_files:
        print("\nArchivos que fallaron:")
        for file_name in failed_files:
            print(f"  - {file_name}")

    return processed_files
