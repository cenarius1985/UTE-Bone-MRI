#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Script para convertir ktraj_data.mat a ktraj_data.npz
"""

import scipy.io
import numpy as np
import os
import sys
import argparse

def convert_mat_to_npz(mat_file_path, npz_file_path=None):
    """
    Convierte un archivo .mat a .npz manteniendo la misma estructura
    
    Args:
        mat_file_path (str): Ruta al archivo .mat
        npz_file_path (str): Ruta de salida .npz (opcional, por defecto usa el mismo nombre)
    """
    # Verificar que el archivo existe
    if not os.path.exists(mat_file_path):
        print(f"❌ ERROR: El archivo {mat_file_path} no existe")
        return False
    
    # Generar nombre de salida si no se proporciona
    if npz_file_path is None:
        npz_file_path = mat_file_path.replace('.mat', '.npz')
    
    try:
        print(f"📂 Cargando archivo .mat: {mat_file_path}")
        # Cargar el archivo .mat
        mat_data = scipy.io.loadmat(mat_file_path)
        
        # Filtrar las claves que no son datos (metadata de MATLAB)
        data_dict = {key: value for key, value in mat_data.items() 
                     if not key.startswith('__')}
        
        print(f"📊 Datos encontrados en el archivo .mat:")
        for key, value in data_dict.items():
            if isinstance(value, np.ndarray):
                print(f"   - {key}: {value.shape} ({value.dtype})")
            else:
                print(f"   - {key}: {type(value)}")
        
        # Guardar como .npz
        print(f"\n💾 Guardando archivo .npz: {npz_file_path}")
        np.savez(npz_file_path, **data_dict)
        
        print(f"✅ Conversión exitosa!")
        print(f"   Archivo de entrada:  {mat_file_path}")
        print(f"   Archivo de salida:   {npz_file_path}")
        
        # Verificar que se puede leer correctamente
        print(f"\n🔍 Verificando archivo .npz...")
        npz_data = np.load(npz_file_path)
        print(f"   Claves en el archivo .npz: {list(npz_data.keys())}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error durante la conversión: {e}")
        import traceback
        traceback.print_exc()
        return False

def find_ktraj_mat_files(root_dir, target_name="ktraj_data.mat"):
    for dirpath, _, filenames in os.walk(root_dir):
        if target_name in filenames:
            yield os.path.join(dirpath, target_name)

def convert_all_ktraj_mat_files(root_dir, target_name="ktraj_data.mat", force=False):
    converted = []
    skipped = []
    failed = []

    for mat_path in find_ktraj_mat_files(root_dir, target_name=target_name):
        npz_path = mat_path[:-4] + ".npz"
        rel = os.path.relpath(mat_path, root_dir)

        if (not force) and os.path.exists(npz_path):
            print(f"⏭️  Saltando (ya existe): {rel}")
            skipped.append(rel)
            continue

        print(f"\n{'='*60}\nConvirtiendo: {rel}\n{'='*60}")
        ok = convert_mat_to_npz(mat_path, npz_path)
        if ok:
            converted.append(rel)
        else:
            failed.append(rel)

    return converted, skipped, failed

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Conversión de .MAT a .NPZ (ktraj_data.mat)")
    parser.add_argument("path", nargs="?", default=".", help="Archivo .mat o carpeta raíz para búsqueda recursiva")
    parser.add_argument("output", nargs="?", default=None, help="Ruta de salida .npz (solo si path es archivo)")
    parser.add_argument("--all", action="store_true", help="Buscar y convertir recursivamente ktraj_data.mat")
    parser.add_argument("--name", default="ktraj_data.mat", help="Nombre del archivo .mat a buscar")
    parser.add_argument("--force", action="store_true", help="Sobrescribir .npz si ya existe")
    args = parser.parse_args()

    target_path = args.path

    if args.all or os.path.isdir(target_path):
        root_dir = os.path.abspath(target_path)
        print("="*60)
        print("BÚSQUEDA Y CONVERSIÓN RECURSIVA DE .MAT A .NPZ")
        print("="*60)
        print(f"📁 Raíz: {root_dir}")
        print(f"🎯 Archivo: {args.name}")
        print(f"♻️  Force: {args.force}")

        converted, skipped, failed = convert_all_ktraj_mat_files(
            root_dir,
            target_name=args.name,
            force=args.force,
        )

        print("\n" + "="*60)
        print("RESUMEN")
        print("="*60)
        print(f"✅ Convertidos: {len(converted)}")
        print(f"⏭️  Saltados:   {len(skipped)}")
        print(f"❌ Fallidos:    {len(failed)}")

        sys.exit(0 if len(failed) == 0 else 1)

    print("="*60)
    print("CONVERSIÓN DE .MAT A .NPZ")
    print("="*60)

    success = convert_mat_to_npz(target_path, args.output)
    sys.exit(0 if success else 1)
