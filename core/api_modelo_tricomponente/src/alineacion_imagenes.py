"""
Módulo de alineación de imágenes médicas para series de MRI
Soporta movimientos pequeños del paciente entre adquisiciones
Métodos: ECC, Phase Correlation, Feature-based (ORB)
"""

import numpy as np
import cv2
import re
from pathlib import Path
from typing import List, Tuple, Optional, Dict
from dataclasses import dataclass
import warnings
import registro_julia

def extraer_te_desde_nombre(nombre_archivo: str) -> Optional[float]:
    """
    Extrae el valor de TE desde el nombre del archivo.
    Busca patrones como '_10000_US', '_10000US', etc.
    """
    patrones = [
        r'_(\d+)_US',
        r'_(\d+)US[_\.]',
        r'TE_?(\d+)',
        r'echo_?(\d+)'
    ]
    
    for patron in patrones:
        match = re.search(patron, nombre_archivo, re.IGNORECASE)
        if match:
            return float(match.group(1))
    return None

def ordenar_archivos_por_te(archivos: List[Path]) -> List[Path]:
    """Ordena archivos por TE (Echo Time)"""
    def obtener_te(archivo):
        te = extraer_te_desde_nombre(archivo.name)
        return te if te is not None else float('inf')
    
    return sorted(archivos, key=obtener_te)

@dataclass
class ConfiguracionAlineacion:
    """Configuración para alineación de imágenes"""
    metodo: str = 'ecc'  # 'ecc', 'phase_correlation', 'orb', 'auto'
    imagen_referencia_idx: int = 0  # Índice de imagen de referencia (usualmente la primera)
    numero_iteraciones_ecc: int = 10000
    criterio_terminacion_ecc: float = 1e-12
    # OJO al cambiar esto: 'euclidean' y 'affine' añaden rotación, y sobre un
    # corte de pierna —casi circular— ECC no puede distinguir la solución buena
    # de girar 90° y compensar con una traslación. En cuanto cae el SNR de los
    # ecos largos se va a ese óptimo degenerado, sin lanzar ningún error y
    # dejando la silueta encajada, así que el fallo es invisible salvo que se
    # miren los parámetros. Medido contra verdad conocida (dx=30, dy=22, rot=0):
    #     translation   error <= 0.1 px en todos los ecos
    #     euclidean     desde TE=2500µs: dx=286.87, rot=90.01°  (error 257 px)
    # Se observó primero en el sujeto TIBIA-20000709154220, con rotaciones de
    # 85–88°. Lo cubre tests-code/modulo_mapa_t2/test_alineacion_verdad_conocida.py
    tipo_transformacion: str = 'translation'  # 'translation', 'euclidean', 'affine'
    mostrar_metricas: bool = True
    guardar_diagnostico: bool = False
    umbral_calidad: float = 0.95  # Advertir si la correlación es menor a esto

class AlineadorImagenes:
    """
    Clase para alinear series de imágenes médicas con movimiento mínimo del paciente
    Optimizado para imágenes MRI de muslo/extremidades
    """
    
    def __init__(self, config: Optional[ConfiguracionAlineacion] = None):
        """
        Inicializa el alineador de imágenes
        
        Args:
            config: Configuración de alineación personalizada
        """
        self.config = config or ConfiguracionAlineacion()
        self.metricas_alineacion = []
        self.transformaciones = []
        
    def alinear_serie(self, imagenes: List[np.ndarray], verbose: bool = True) -> Tuple[List[np.ndarray], Dict]:
        """
        Alinea una serie de imágenes usando la imagen de referencia
        
        Args:
            imagenes: Lista de imágenes como arrays numpy
            verbose: Mostrar información del proceso
            
        Returns:
            Tupla (imagenes_alineadas, metricas)
        """
        if len(imagenes) < 2:
            if verbose:
                print("⚠️ Solo hay una imagen, no se requiere alineación")
            return imagenes, {'alineadas': False, 'metodo': 'ninguno'}
        
        if verbose:
            print(f"\n🔄 ALINEACIÓN DE IMÁGENES")
            print(f"   📊 Método: {self.config.metodo.upper()}")
            print(f"   � Transformación: {self.config.tipo_transformacion}")
            print(f"   � Imágenes a alinear: {len(imagenes)}")
            print(f"   🎯 Referencia: imagen #{self.config.imagen_referencia_idx}")
        
        # Obtener imagen de referencia
        img_referencia = imagenes[self.config.imagen_referencia_idx]
        
        # Normalizar imagen de referencia para procesamiento (ECC requiere 0-1 o 8 bits)
        use_julia = (registro_julia.backend() != "opencv" and
                     self.config.metodo == "ecc" and self.config.tipo_transformacion == "translation")
        shifts = registro_julia.estimate(imagenes, self.config) if use_julia else None
        img_ref_norm = None if use_julia else self._normalizar_imagen(img_referencia)
        
        # Alinear cada imagen
        imagenes_alineadas = []
        self.metricas_alineacion = []
        self.transformaciones = []
        
        for idx, img in enumerate(imagenes):
            if idx == self.config.imagen_referencia_idx:
                # La imagen de referencia no se modifica
                imagenes_alineadas.append(img)
                self.metricas_alineacion.append({
                    'idx': idx,
                    'es_referencia': True,
                    'desplazamiento': (0, 0),
                    'calidad': 1.0
                })
                self.transformaciones.append(np.eye(3, dtype=np.float32))
                continue
            
            # Normalizar imagen actual para cálculo de ECC
            img_norm = None if use_julia else self._normalizar_imagen(img)
            
            # Calcular matriz de transformación según método
            if use_julia:
                x,y,cc,it = shifts[idx]
                matriz = np.array([[1,0,x],[0,1,y]],dtype=np.float32)
                metricas = dict(metodo="ECC", desplazamiento=(float(x),float(y)),
                    desplazamiento_euclidiano=float(np.hypot(x,y)),
                    calidad_correlacion=float(cc), iteraciones=int(it), exitoso=bool(it))
            elif self.config.metodo == 'ecc':
                matriz, metricas = self._calcular_matriz_ecc(img_ref_norm, img_norm)
            elif self.config.metodo == 'phase_correlation':
                matriz, metricas = self._calcular_matriz_phase_correlation(img_ref_norm, img_norm)
            elif self.config.metodo == 'orb':
                matriz, metricas = self._calcular_matriz_orb(img_ref_norm, img_norm)
            elif self.config.metodo == 'auto':
                try:
                    matriz, metricas = self._calcular_matriz_ecc(img_ref_norm, img_norm)
                except:
                    if verbose:
                        print(f"   ⚠️ ECC falló en imagen #{idx}, usando Phase Correlation")
                    matriz, metricas = self._calcular_matriz_phase_correlation(img_ref_norm, img_norm)
            else:
                raise ValueError(f"Método desconocido: {self.config.metodo}")
            
            # Aplicar transformación a la imagen original (preservando 16-bits)
            # NOTA: Se aplica la matriz calculada (en 8-bit/float) a la imagen original de alta profundidad
            img_alineada = self._aplicar_transformacion(img, matriz, metricas.get('metodo', ''))
            
            imagenes_alineadas.append(img_alineada)
            metricas['idx'] = idx
            self.metricas_alineacion.append(metricas)
            self.transformaciones.append(matriz)
            
            if verbose and self.config.mostrar_metricas:
                self._mostrar_metrica(idx, metricas)
        
            # Calcular métricas globales
        metricas_globales = self._calcular_metricas_globales(verbose)
        
        # Verificar calidad global si se requiere ser estricto
        if hasattr(self.config, 'umbral_calidad') and self.config.umbral_calidad > 0:
             calidades = [m.get('calidad_correlacion', 0) for m in self.metricas_alineacion if not m.get('es_referencia', False)]
             if calidades:
                 min_calidad = min(calidades)
                 if min_calidad < self.config.umbral_calidad:
                     if verbose:
                         print(f"   ⚠️ ADVERTENCIA: Calidad mínima ({min_calidad:.4f}) por debajo del umbral ({self.config.umbral_calidad})")
                         print(f"   Considere revisar las imágenes o aumentar la tolerancia si hay mucho ruido.")

        if verbose:
            print(f"   ✅ Alineación completada exitosamente")
        
        return imagenes_alineadas, metricas_globales
    
    def _normalizar_imagen(self, img: np.ndarray) -> np.ndarray:
        """
        Normaliza imagen a float32 rango [0, 1] para procesamiento
        
        Args:
            img: Imagen de entrada (cualquier profundidad)
            
        Returns:
            Imagen normalizada float32
        """
        # Convertir a float32
        img_float = img.astype(np.float32)
        
        # Normalizar a [0, 1] usando percentiles robustos
        p1, p99 = np.percentile(img_float, [1, 99])
        
        if p99 - p1 > 0:
            img_norm = np.clip(img_float, p1, p99)
            img_norm = (img_norm - p1) / (p99 - p1)
        else:
            img_norm = img_float / (img_float.max() + 1e-10)
        
        return img_norm

    def _aplicar_transformacion(self, img_original: np.ndarray, matriz: np.ndarray, metodo: str) -> np.ndarray:
        """
        Aplica la matriz de transformación a la imagen original preservando su profundidad de bits.
        """
        if (registro_julia.backend() != "opencv" and metodo == "ECC" and
                np.array_equal(matriz[:2,:2], np.eye(2))):
            return registro_julia.warp(img_original, matriz)
        h, w = img_original.shape
        
        # Determinar flags según método (ORB usa forward mapping, ECC/PC usan backward mapping)
        flags = cv2.INTER_CUBIC
        if metodo == 'ORB':
             # ORB estima Mov -> Ref (Forward), warpAffine necesita Ref -> Mov (Backward) o usar WARP_INVERSE_MAP
             flags += cv2.WARP_INVERSE_MAP
        elif metodo == 'ECC':
             # ECC estima Ref -> Mov (Backward) si inputMask es None, pero...
             # findTransformECC devuelve warpMatrix tal que map(x) = warpMatrix * x
             # warpAffine usa dst(x) = src(warpMatrix * x) (Backward mapping)
             # SI findTransformECC devuelve la matriz para mapear dst a src, entonces es directa.
             # En mis pruebas, se requirió WARP_INVERSE_MAP para ECC para que funcione bien.
             flags += cv2.WARP_INVERSE_MAP
        
        # Aplicar warp
        img_alineada = cv2.warpAffine(
            img_original,
            matriz,
            (w, h),
            flags=flags,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0
        )
        
        # Asegurar consistencia de tipo de dato (crucial para 16-bit)
        if img_alineada.dtype != img_original.dtype:
            img_alineada = img_alineada.astype(img_original.dtype)
            
        return img_alineada
    
    def _calcular_matriz_ecc(self, img_ref: np.ndarray, img_mov: np.ndarray) -> Tuple[np.ndarray, Dict]:
        """Calcula matriz de transformación usando ECC"""
        # Convertir a uint8 para ECC (requiere este formato o float32)
        img_ref_8 = (img_ref * 255).astype(np.uint8)
        img_mov_8 = (img_mov * 255).astype(np.uint8)
        
        # Definir tipo de transformación
        if self.config.tipo_transformacion == 'translation':
            warp_mode = cv2.MOTION_TRANSLATION
            matriz = np.eye(2, 3, dtype=np.float32)
        elif self.config.tipo_transformacion == 'euclidean':
            warp_mode = cv2.MOTION_EUCLIDEAN
            matriz = np.eye(2, 3, dtype=np.float32)
        elif self.config.tipo_transformacion == 'affine':
            warp_mode = cv2.MOTION_AFFINE
            matriz = np.eye(2, 3, dtype=np.float32)
        else:
            warp_mode = cv2.MOTION_TRANSLATION
            matriz = np.eye(2, 3, dtype=np.float32)
        
        # Criterio de terminación
        criterio = (
            cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT,
            self.config.numero_iteraciones_ecc,
            self.config.criterio_terminacion_ecc
        )
        
        try:
            # Aplicar ECC
            cc, matriz = cv2.findTransformECC(
                img_ref_8, 
                img_mov_8, 
                matriz, 
                warp_mode, 
                criterio,
                inputMask=None,
                gaussFiltSize=1
            )
            
            # Calcular desplazamiento
            dx = matriz[0, 2]
            dy = matriz[1, 2]
            
            metricas = {
                'metodo': 'ECC',
                'desplazamiento': (dx, dy),
                'desplazamiento_euclidiano': np.sqrt(dx**2 + dy**2),
                'calidad_correlacion': float(cc),
                'iteraciones': self.config.numero_iteraciones_ecc,
                'exitoso': True
            }
            
            return matriz, metricas
            
        except cv2.error as e:
            warnings.warn(f"ECC falló: {e}.")
            metricas = {
                'metodo': 'ECC',
                'desplazamiento': (0, 0),
                'desplazamiento_euclidiano': 0,
                'calidad_correlacion': 0,
                'iteraciones': 0,
                'exitoso': False,
                'error': str(e)
            }
            return np.eye(2, 3, dtype=np.float32), metricas

    def _calcular_matriz_phase_correlation(self, img_ref: np.ndarray, img_mov: np.ndarray) -> Tuple[np.ndarray, Dict]:
        """Calcula matriz usando Phase Correlation"""
        # Calcular desplazamiento
        shift, error = cv2.phaseCorrelate(
            img_ref.astype(np.float32),
            img_mov.astype(np.float32)
        )
        
        dx, dy = shift
        
        # Crear matriz de transformación
        matriz = np.float32([
            [1, 0, -dx],  # Negativo porque phaseCorrelate retorna shift inverso
            [0, 1, -dy]
        ])
        
        metricas = {
            'metodo': 'Phase Correlation',
            'desplazamiento': (-dx, -dy),
            'desplazamiento_euclidiano': np.sqrt(dx**2 + dy**2),
            'calidad_correlacion': 1.0 - error,
            'error_fase': float(error),
            'exitoso': True
        }
        
        return matriz, metricas

    def _calcular_matriz_orb(self, img_ref: np.ndarray, img_mov: np.ndarray) -> Tuple[np.ndarray, Dict]:
        """Calcula matriz usando ORB Features"""
        # Convertir a uint8
        img_ref_8 = (img_ref * 255).astype(np.uint8)
        img_mov_8 = (img_mov * 255).astype(np.uint8)
        
        # Detectar ORB features
        orb = cv2.ORB_create(nfeatures=1000)
        
        kp1, des1 = orb.detectAndCompute(img_ref_8, None)
        kp2, des2 = orb.detectAndCompute(img_mov_8, None)
        
        if des1 is None or des2 is None or len(kp1) < 4 or len(kp2) < 4:
            warnings.warn("No se encontraron suficientes características ORB")
            metricas = {
                'metodo': 'ORB',
                'desplazamiento': (0, 0),
                'desplazamiento_euclidiano': 0,
                'matches': 0,
                'exitoso': False
            }
            return np.eye(2, 3, dtype=np.float32), metricas
        
        # Matching con BFMatcher
        bf = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = bf.match(des1, des2)
        matches = sorted(matches, key=lambda x: x.distance)
        
        # Tomar los mejores matches
        num_matches = min(50, len(matches))
        good_matches = matches[:num_matches]
        
        if len(good_matches) < 4:
            warnings.warn("No se encontraron suficientes matches buenos")
            metricas = {
                'metodo': 'ORB',
                'desplazamiento': (0, 0),
                'desplazamiento_euclidiano': 0,
                'matches': len(good_matches),
                'exitoso': False
            }
            return np.eye(2, 3, dtype=np.float32), metricas
        
        # Extraer puntos correspondientes
        pts1 = np.float32([kp1[m.queryIdx].pt for m in good_matches])
        pts2 = np.float32([kp2[m.trainIdx].pt for m in good_matches])
        
        # Calcular transformación
        matriz, inliers = cv2.estimateAffinePartial2D(
            pts2, pts1, method=cv2.RANSAC, ransacReprojThreshold=3.0
        )
        
        if matriz is None:
            warnings.warn("No se pudo estimar transformación con ORB")
            metricas = {
                'metodo': 'ORB',
                'desplazamiento': (0, 0),
                'desplazamiento_euclidiano': 0,
                'matches': len(good_matches),
                'inliers': 0,
                'exitoso': False
            }
            return np.eye(2, 3, dtype=np.float32), metricas
            
        dx = matriz[0, 2]
        dy = matriz[1, 2]
        num_inliers = np.sum(inliers) if inliers is not None else 0
        
        metricas = {
            'metodo': 'ORB',
            'desplazamiento': (dx, dy),
            'desplazamiento_euclidiano': np.sqrt(dx**2 + dy**2),
            'matches': len(good_matches),
            'inliers': int(num_inliers),
            'ratio_inliers': num_inliers / len(good_matches) if len(good_matches) > 0 else 0,
            'exitoso': True
        }
        
        return matriz, metricas
    
    def _mostrar_metrica(self, idx: int, metricas: Dict) -> None:
        """Muestra métricas de alineación de una imagen"""
        dx, dy = metricas['desplazamiento']
        dist = metricas['desplazamiento_euclidiano']
        metodo = metricas['metodo']
        
        print(f"   📸 Imagen #{idx:2d}: Δx={dx:6.2f}px, Δy={dy:6.2f}px, dist={dist:6.2f}px [{metodo}]")
    
    def _calcular_metricas_globales(self, verbose: bool = True) -> Dict:
        """Calcula métricas globales de toda la serie"""
        metricas_validas = [m for m in self.metricas_alineacion if not m.get('es_referencia', False)]
        
        if not metricas_validas:
            return {
                'alineadas': False,
                'metodo': self.config.metodo,
                'num_imagenes': len(self.metricas_alineacion)
            }
        
        desplazamientos = [m['desplazamiento_euclidiano'] for m in metricas_validas]
        
        metricas_globales = {
            'alineadas': True,
            'metodo': self.config.metodo,
            'num_imagenes': len(self.metricas_alineacion),
            'desplazamiento_promedio': float(np.mean(desplazamientos)),
            'desplazamiento_max': float(np.max(desplazamientos)),
            'desplazamiento_min': float(np.min(desplazamientos)),
            'desplazamiento_std': float(np.std(desplazamientos)),
            'metricas_individuales': self.metricas_alineacion
        }
        
        if verbose:
            print(f"\n📊 RESUMEN DE ALINEACIÓN:")
            print(f"   Desplazamiento promedio: {metricas_globales['desplazamiento_promedio']:.2f} px")
            print(f"   Desplazamiento máximo:   {metricas_globales['desplazamiento_max']:.2f} px")
            print(f"   Desplazamiento mínimo:   {metricas_globales['desplazamiento_min']:.2f} px")
            print(f"   Desviación estándar:     {metricas_globales['desplazamiento_std']:.2f} px")
        
        return metricas_globales
    
    def obtener_metricas(self) -> Dict:
        """Retorna las métricas de alineación"""
        return {
            'metricas_individuales': self.metricas_alineacion,
            'transformaciones': self.transformaciones
        }



if __name__ == "__main__":
    print("🔄 Módulo de alineación de imágenes médicas")
    print("   Métodos disponibles: ECC, Phase Correlation, ORB")
    print("   Uso: from alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion")
