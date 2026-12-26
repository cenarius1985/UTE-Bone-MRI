#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Script principal para reconstrucción radial de imágenes MRI
Compatible con entorno Docker y ejecución local
"""

import os
import glob
import sys

# Agregar el directorio actual al path
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)

# Importar módulos locales
from src.utils import check_required_files
from src.coordinador import process_batch
from src.extraer_rawdata import extract_rawdata_batch

def main():
    """Función principal del script de reconstrucción"""
    
    print("="*60)
    print("RECONSTRUCCIÓN RADIAL DE IMÁGENES MRI")
    print("="*60)
    print("Motor Julia/CUDA.jl")
    # Configurar directorio base de datos (relativo al script)
    # En Docker será /workspace/radial-reconstruction/data
    # En local será radial-reconstruction/data
    data_base_dir = os.path.join(script_dir, 'data')
    
    # Crear directorio de datos si no existe (por si acaso)
    if not os.path.exists(data_base_dir):
        print(f"\n⚠️ El directorio 'data' no existe: {data_base_dir}")
        print("Creándolo para que puedas colocar tus carpetas allí...")
        try:
            os.makedirs(data_base_dir, exist_ok=True)
            return 0
        except Exception as e:
            print(f"ERROR: No se pudo crear el directorio: {e}")
            return 1

    # Buscar ktraj_data.npz recursivamente SOLO dentro de 'data'
    print(f"\n🔎 Buscando archivos 'ktraj_data.npz' recursivamente dentro de: {data_base_dir}")
    
    ktraj_locations = []
    for root, dirs, files in os.walk(data_base_dir):
        if 'ktraj_data.npz' in files:
            ktraj_locations.append(root)
            
    if not ktraj_locations:
        print(f"\n❌ No se encontraron archivos 'ktraj_data.npz' en ninguna subcarpeta de {data_base_dir}")
        print("Asegúrate de copiar tus carpetas con datos dentro de 'data/'")
        return 1
        
    print(f"\n✅ Se encontraron {len(ktraj_locations)} directorios con 'ktraj_data.npz':")
    for loc in ktraj_locations:
        print(f"  - {loc}")
        
    success_count = 0
    
    for current_data_dir in ktraj_locations:
        print("\n" + "#"*80)
        print(f"🚀 PROCESANDO DIRECTORIO: {current_data_dir}")
        print("#"*80)
        
        # Verificar existencia de archivos críticos en este directorio
        if check_required_files(current_data_dir):
            print("✅ Todos los archivos necesarios están disponibles.")
            
            # PASO 1: Extraer raw data de archivos .dat en este directorio
            print("\n" + "="*60)
            print("PASO 1: EXTRACCIÓN DE RAW DATA")
            print("="*60)
            
            # Verificar si hay archivos .dat para procesar
            dat_files = glob.glob(os.path.join(current_data_dir, "*.dat"))
            
            if dat_files:
                print(f"Se encontraron {len(dat_files)} archivos .dat para extraer raw data.")
                print("Iniciando extracción de raw data...")
                
                try:
                    # Extraer raw data de todos los archivos .dat
                    extracted_dir = os.path.join(current_data_dir, "extracted_rawdata")
                    extracted_files = extract_rawdata_batch(current_data_dir, output_folder=extracted_dir)
                    
                    if extracted_files:
                        print(f"\n✅ Extracción completada exitosamente: {len(extracted_files)} archivos procesados")
                    else:
                        print("\n⚠️  No se pudieron extraer datos de ningún archivo .dat")
                except Exception as e:
                    print(f"\n❌ Error durante la extracción de raw data: {e}")
                    print("Continuando con archivos existentes...")
            else:
                print("No se encontraron archivos .dat en el directorio.")
            
            # PASO 2: Procesar reconstrucciones en este directorio
            print("\n" + "="*60)
            print("PASO 2: RECONSTRUCCIÓN DE IMÁGENES")
            print("="*60)
            
            try:
                # Usar el directorio actual como data_dir
                process_batch(data_dir=current_data_dir)
                print(f"\n✅ PROCESAMIENTO COMPLETADO PARA: {current_data_dir}")
                success_count += 1
            except Exception as e:
                print(f"\n❌ ERROR DURANTE EL PROCESAMIENTO EN {current_data_dir}: {e}")
                import traceback
                traceback.print_exc()
        else:
            print(f"\n⚠️  Saltando {current_data_dir} por falta de archivos necesarios.")

    print("\n" + "="*80)
    print(f"🎉 RESUMEN FINAL: {success_count}/{len(ktraj_locations)} directorios procesados exitosamente")
    print("="*80)
    
    return 0 if success_count > 0 else 1

if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
