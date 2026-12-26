import re
import numpy as np
import pandas as pd
import cv2
import matplotlib.pyplot as plt
from pathlib import Path
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass
from alineacion_imagenes import AlineadorImagenes, ConfiguracionAlineacion

@dataclass
class ConfiguracionROI:
    """Configuración para extracción de ROI"""
    radio_tejido: int = 50
    radio_ruido: int = 30
    radio_medula: int = 30 # Nuevo
    posicion_tejido: Tuple[int, int] = (256, 256)
    posicion_ruido: Tuple[int, int] = (100, 100)
    posicion_medula: Optional[Tuple[int, int]] = None # Nuevo
    tipo_tejido: str = "tejido"
    poligono_tejido: Optional[List[Tuple[int, int]]] = None
    poligono_ruido: Optional[List[Tuple[int, int]]] = None
    poligono_medula: Optional[List[Tuple[int, int]]] = None # Nuevo
    # Selección directa de píxeles de TEJIDO (feature "decaimiento rápido").
    # Cuando está presente, la máscara de TEJIDO se construye desde estos píxeles
    # dispersos en lugar de círculo/polígono. Sólo aplica a TEJIDO.
    pixeles_tejido: Optional[List[Tuple[int, int]]] = None
    # Parámetros de alineación de imágenes
    alinear_imagenes: bool = False
    metodo_alineacion: str = 'ecc'
    imagen_referencia_alineacion: int = 0


def _texto_valor_preview(valor: float) -> str:
    """
    Un valor de señal para el título de la vista previa (sólo dibujo): con las
    cifras que se leen. Entero si es grande, un decimal si va de 1 a 100, y
    notación científica si es más chico —la señal del NPY crudo está en
    unidades físicas (~1e-4) y sin decimales salía «0».
    """
    v = float(valor)
    if abs(v) >= 100:
        return f"{v:.0f}"
    if abs(v) >= 1:
        return f"{v:.1f}"
    return f"{v:.2e}"

class ExtractorROI:
    """
    Clase para extraer ROIs circulares de imágenes PNG y calcular estadísticas
    para análisis de relajación transversal T2*.
    """
    
    def __init__(self, carpeta_imagenes: str, configuracion: ConfiguracionROI = None,
                 carpeta_ruido: str = None):
        """
        Inicializa el extractor de ROI

        Args:
            carpeta_imagenes: Ruta a la carpeta con imágenes PNG
            configuracion: Configuración de ROI personalizada
            carpeta_ruido: Carpeta con las imágenes SIN alinear (contraparte de
                carpeta_imagenes cuando ésta es *_alineadas). La ROI de RUIDO se
                mide ahí: la interpolación de la alineación es un pasa-bajos que
                aplasta el STD del fondo a la mitad (verificado 2026-08-14,
                runbook actualizacion-core-analisis-t2.md §E) y con él la σ del
                ajuste. El fondo no se mueve con el registro, así que la misma
                máscara sobre la imagen cruda mide el ruido verdadero.
                None → comportamiento anterior (todo sobre carpeta_imagenes).
        """
        self.carpeta_imagenes = Path(carpeta_imagenes)
        self.configuracion = configuracion or ConfiguracionROI()
        self.carpeta_ruido = Path(carpeta_ruido) if carpeta_ruido else None
        self.imagenes_info = []
        self.resultados = []
        self.modo_interactivo = False
        self.metricas_alineacion = None  # Métricas de alineación de imágenes

        # Verificar que la carpeta existe
        if not self.carpeta_imagenes.exists():
            raise FileNotFoundError(f"Carpeta no encontrada: {carpeta_imagenes}")
        
        print(f"🔍 Extractor ROI inicializado")
        print(f"   📁 Carpeta PNG: {self.carpeta_imagenes}")
        print(f"   ⚙️ Configuración: {self.configuracion}")
    


    def cargar_imagenes(self) -> None:
        """
        Carga las imágenes de la carpeta. Admite PNG y NPY.

        ⚠️ PARA CUANTIFICAR, USAR NPY COMPLEJO, NO PNG.

        Los PNG (y los NPY de magnitud) llevan aplicado el `echo_scale_factor`
        de la reconstrucción, que amplifica cada eco por
        `primer_eco_max / eco_max` para preservar contraste visual. Eso
        **aplana el decaimiento**, que es justo lo que mide la relaxometría:
        medido sobre un sujeto real, la ROI cortical decae 3.9x en el PNG
        frente a 13.4x en el complejo crudo, y T2_pw sale 16.3 ms en vez de
        6.4 ms.

        `numpy/complex/` se guarda con `normalize_16bit=False`, en unidades
        físicas y sin escalar. Apuntar `carpeta_imagenes` ahí para cuantificar;
        los PNG siguen valiendo para mirar y para seleccionar ROI.
        """
        archivos_png = sorted(self.carpeta_imagenes.glob("*.png"))
        archivos_npy = sorted(self.carpeta_imagenes.glob("*.npy"))

        if not archivos_png and not archivos_npy:
            raise ValueError(
                f"No se encontraron archivos PNG ni NPY en: {self.carpeta_imagenes}")

        archivos = archivos_npy if archivos_npy else archivos_png
        es_npy = bool(archivos_npy)

        if es_npy:
            print(f"📸 Cargando {len(archivos)} imágenes NPY "
                  f"(sin escalado por eco — apto para cuantificar)...")
        else:
            print(f"📸 Cargando {len(archivos)} imágenes PNG...")
            print(f"   ⚠️  Los PNG llevan echo_scale_factor: el decaimiento está "
                  f"aplanado.\n"
                  f"      Para cuantificar T2* usar la carpeta numpy/complex/.")

        for archivo in archivos:
            te_valor = self.extraer_te_desde_nombre(archivo.name)

            if es_npy:
                try:
                    datos = np.load(str(archivo))
                except Exception as exc:
                    print(f"   ❌ Error cargando {archivo.name}: {exc}")
                    continue
                # El complejo crudo lleva la magnitud en su módulo
                img_original = np.abs(datos) if np.iscomplexobj(datos) else datos.astype(float)
            else:
                # Cargar imagen preservando 16-bit
                img_original = cv2.imread(str(archivo),
                                          cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
            if img_original is None:
                print(f"   ❌ Error cargando: {archivo.name}")
                continue

            # Detectar profundidad
            max_val = np.max(img_original)
            if np.issubdtype(np.asarray(img_original).dtype, np.floating):
                # Datos en unidades físicas (NPY crudo): no son enteros de N bits.
                # Se marca 32 para que tomen la rama de normalización por
                # percentiles del display; los cálculos usan el original.
                profundidad = 32
            elif max_val <= 255:
                profundidad = 8
            elif max_val <= 4095:
                profundidad = 12
            elif max_val <= 65535:
                profundidad = 16
            else:
                profundidad = 32
            
            print(f"   🔧 Imagen {archivo.name} detectada como {profundidad}-bit (max: {max_val})")
            
            # Crear imagen para display (normalizada) pero mantener original para cálculos
            if profundidad > 8:
                p1 = np.percentile(img_original, 1)
                p99 = np.percentile(img_original, 99)
                img_clipped = np.clip(img_original, p1, p99)
                
                if p99 > p1:
                    img_norm = (img_clipped - p1) / (p99 - p1)
                    img_norm = np.clip(img_norm, 0, 1)
                    img_display = (img_norm * 255).astype(np.uint8)
                else:
                    img_display = img_original.astype(np.uint8)
                
                print(f"      → Display normalizada, cálculos usan valores originales [0, {max_val}]")
            else:
                img_display = img_original.copy()
            
            info = {
                'archivo': archivo,
                'nombre': archivo.name,
                'te': te_valor,
                'dimensiones': img_original.shape,
                'imagen': img_display,  # Para preview
                'imagen_original': img_original,  # Para cálculos (fallback PNG)
                'profundidad_bits': profundidad,
                'valor_maximo': max_val
            }

            
            self.imagenes_info.append(info)
        
        # Ordenar por TE
        imagenes_con_te = [img for img in self.imagenes_info if img['te'] is not None]
        imagenes_sin_te = [img for img in self.imagenes_info if img['te'] is None]
        
        if imagenes_con_te:
            imagenes_con_te.sort(key=lambda x: x['te'])
            self.imagenes_info = imagenes_con_te + imagenes_sin_te
        
        print(f"   ✅ {len(self.imagenes_info)} imágenes cargadas correctamente")
        if imagenes_sin_te:
            print(f"   ⚠️ {len(imagenes_sin_te)} imágenes sin valor TE")
        

        # ALINEACIÓN DE IMÁGENES (si está habilitada)
        if self.configuracion.alinear_imagenes and len(self.imagenes_info) > 1:
            self._alinear_serie_imagenes()
    
    def _alinear_serie_imagenes(self) -> None:
        """
        Alinea todas las imágenes cargadas usando la imagen de referencia
        Actualiza las imágenes en self.imagenes_info con las versiones alineadas
        """
        print(f"\n🔄 Iniciando alineación de imágenes...")
        print(f"   ⚠️  IMPORTANTE: Las coordenadas ROI deben seleccionarse DESPUÉS de la alineación")
        print(f"   ⚠️  Si ya seleccionaste ROI, las coordenadas estarán DESPLAZADAS")
        
        # Crear configuración de alineación
        config_alineacion = ConfiguracionAlineacion(
            metodo=self.configuracion.metodo_alineacion,
            imagen_referencia_idx=self.configuracion.imagen_referencia_alineacion,
            mostrar_metricas=True
        )
        
        # Extraer imágenes originales (para cálculos)
        imagenes_originales = [info['imagen_original'] for info in self.imagenes_info]
        
        # Crear alineador y alinear serie
        alineador = AlineadorImagenes(config_alineacion)
        imagenes_alineadas, metricas = alineador.alinear_serie(imagenes_originales, verbose=True)
        
        # Guardar métricas
        self.metricas_alineacion = metricas
        
        # Actualizar imágenes en imagenes_info
        for i, img_alineada in enumerate(imagenes_alineadas):
            # Actualizar imagen original (16-bit) alineada
            self.imagenes_info[i]['imagen_original'] = img_alineada
            
            # Regenerar imagen display (8-bit normalizada) a partir de la alineada
            p1 = np.percentile(img_alineada, 1)
            p99 = np.percentile(img_alineada, 99)
            
            if p99 - p1 > 0:
                img_clipped = np.clip(img_alineada, p1, p99)
                img_norm = (img_clipped - p1) / (p99 - p1)
                img_display = (img_norm * 255).astype(np.uint8)
            else:
                img_display = np.zeros_like(img_alineada, dtype=np.uint8)
            
            self.imagenes_info[i]['imagen'] = img_display
        
        print(f"   ✅ Imágenes alineadas y actualizadas correctamente\n")
            
    def _cargar_imagen_calculo(self, carpeta: Path, nombre: str):
        """
        Carga una imagen de `carpeta` en valores ORIGINALES (para cálculo), con
        el mismo criterio que cargar_imagenes: módulo si es NPY complejo, float
        si es NPY real, o PNG preservando la profundidad. Devuelve None si el
        archivo no existe o la carga falla — el llamador decide el fallback.
        """
        archivo = carpeta / nombre
        if not archivo.exists():
            return None
        try:
            if archivo.suffix.lower() == ".npy":
                datos = np.load(str(archivo))
                return np.abs(datos) if np.iscomplexobj(datos) else datos.astype(float)
            return cv2.imread(str(archivo),
                              cv2.IMREAD_ANYDEPTH | cv2.IMREAD_GRAYSCALE)
        except Exception as exc:
            print(f"   ⚠️ Error cargando contraparte {archivo}: {exc}")
            return None

    def procesar_imagen(self, info_imagen: Dict) -> Dict:
        """Procesa una imagen individual"""
        imagen_display = info_imagen['imagen']
        imagen_calculo = info_imagen.get('imagen_original', imagen_display)
        nombre = info_imagen['nombre']
        te = info_imagen['te']
        profundidad = info_imagen.get('profundidad_bits', 8)
        valor_max = info_imagen.get('valor_maximo', 255)
        
        print(f"   🔬 Procesando: {nombre} ({profundidad}-bit, max: {valor_max})")
        
        # Crear máscaras
        if self.configuracion.pixeles_tejido:
            mascara_tejido = self.crear_mascara_pixeles(imagen_calculo.shape, self.configuracion.pixeles_tejido)
        elif self.configuracion.poligono_tejido:
            mascara_tejido = self.crear_mascara_poligonal(imagen_calculo.shape, self.configuracion.poligono_tejido)
        else:
            mascara_tejido = self.crear_mascara_circular(imagen_calculo.shape, self.configuracion.posicion_tejido, self.configuracion.radio_tejido)
        
        if self.configuracion.poligono_ruido:
            mascara_ruido = self.crear_mascara_poligonal(imagen_calculo.shape, self.configuracion.poligono_ruido)
        else:
            mascara_ruido = self.crear_mascara_circular(imagen_calculo.shape, self.configuracion.posicion_ruido, self.configuracion.radio_ruido)
            
        # Máscara Médula (Opcional)
        mascara_medula = None
        if self.configuracion.posicion_medula or self.configuracion.poligono_medula:
            if self.configuracion.poligono_medula:
                mascara_medula = self.crear_mascara_poligonal(imagen_calculo.shape, self.configuracion.poligono_medula)
            elif self.configuracion.posicion_medula:
                mascara_medula = self.crear_mascara_circular(imagen_calculo.shape, self.configuracion.posicion_medula, self.configuracion.radio_medula)

        # A reference selected more than once contributes each pixel once.
        for name in ("RUIDO","MEDULA"):
            items=[r for r in getattr(self,"reference_rois",()) if r.nombre==name]
            if len(items)>1:
                mask=np.zeros(imagen_calculo.shape,dtype=bool)
                for r in items:
                    mask |= (self.crear_mascara_poligonal(mask.shape,r.points) if r.tipo=="libre"
                             else self.crear_mascara_circular(mask.shape,(r.cx,r.cy),r.r)).astype(bool)
                if name=="RUIDO":
                    mascara_ruido=mask
                else:
                    mascara_medula=mask
        self.analysis_masks = (mascara_tejido, mascara_medula)
        # USAR imagen_calculo (16-bit) para estadísticas
        stats_tejido = self.extraer_estadisticas_roi(imagen_calculo, mascara_tejido)
        stats_ruido = self.extraer_estadisticas_roi(imagen_calculo, mascara_ruido)

        # ── ROI de RUIDO sobre la imagen SIN alinear ──────────────────────────
        # Misma máscara, imagen cruda: el fondo no se mueve con el registro y
        # así se esquiva el suavizado de la interpolación (STD ×0.5 medido).
        # Guardas ante la caída silenciosa: si la contraparte no existe, tiene
        # otra forma, o la ROI parece haber quedado sobre tejido (media > 25 %
        # de la señal del tejido — un registro con traslación grande pudo
        # moverla), se mantiene el valor de la imagen alineada y se avisa.
        if self.carpeta_ruido is not None:
            img_ruido = self._cargar_imagen_calculo(self.carpeta_ruido, nombre)
            if img_ruido is None or img_ruido.shape != imagen_calculo.shape:
                print(f"      ⚠️ Sin contraparte sin alinear para {nombre}: "
                      f"ruido medido en la alineada.")
            else:
                stats_crudo = self.extraer_estadisticas_roi(img_ruido, mascara_ruido)
                sobre_tejido = (
                    stats_tejido['promedio'] > 0
                    and stats_crudo['promedio'] > 0.25 * stats_tejido['promedio']
                )
                if sobre_tejido:
                    print(f"      ⚠️ ROI de ruido sospechosa en la imagen cruda "
                          f"(media {stats_crudo['promedio']:.1f} ≈ tejido "
                          f"{stats_tejido['promedio']:.1f}): se usa la alineada.")
                else:
                    stats_ruido = stats_crudo
        
        stats_medula = {'promedio': 0.0, 'desviacion_estandar': 0.0}
        if mascara_medula is not None:
            stats_medula = self.extraer_estadisticas_roi(imagen_calculo, mascara_medula)
        
        # Calcular SNR
        if stats_ruido['desviacion_estandar'] > 0:
            snr_db = 20 * np.log10((stats_tejido['promedio'] + 1e-10) / (stats_ruido['desviacion_estandar'] + 1e-10))
            snr_ratio = stats_tejido['promedio'] / stats_ruido['desviacion_estandar']
        else:
            snr_db = float('inf') if stats_tejido['promedio'] > 0 else 0.0
            snr_ratio = float('inf') if stats_tejido['promedio'] > 0 else 0.0
        
        # RESULTADO
        resultado = {
            'archivo': nombre,
            'TE': te if te is not None else 0.0,
            'Promedio': stats_tejido['promedio'],
            'Desviacion_Std': stats_tejido['desviacion_estandar'],
            'STD Tejido': stats_tejido['desviacion_estandar'],
            'Mediana': stats_tejido['mediana'],
            'Min': stats_tejido['min'],
            'Max': stats_tejido['max'],
            'Num Pixeles Tejido': stats_tejido['num_pixeles'],
            'STD Ruido': stats_ruido['desviacion_estandar'],
            'Promedio Ruido': stats_ruido['promedio'],
            'Promedio Medula': stats_medula['promedio'], # Nuevo
            'STD Medula': stats_medula['desviacion_estandar'], # Nuevo
            'SNR': snr_db,
            'SNR_Ratio': snr_ratio,
            'Radio Tejido': self.configuracion.radio_tejido,
            'Posicion Tejido X': self.configuracion.posicion_tejido[0],
            'Posicion Tejido Y': self.configuracion.posicion_tejido[1],
            'Radio Ruido': self.configuracion.radio_ruido,
            'Posicion Ruido X': self.configuracion.posicion_ruido[0],
            'Posicion Ruido Y': self.configuracion.posicion_ruido[1],
            'Tipo Tejido': self.configuracion.tipo_tejido
        }
        
        if self.configuracion.posicion_medula:
            resultado['Posicion Medula X'] = self.configuracion.posicion_medula[0]
            resultado['Posicion Medula Y'] = self.configuracion.posicion_medula[1]
            resultado['Radio Medula'] = self.configuracion.radio_medula
        
        print(f"      ✅ Promedio: {stats_tejido['promedio']:.1f}, STD: {stats_tejido['desviacion_estandar']:.1f}, SNR: {snr_db:.1f} dB")
        if mascara_medula is not None:
            print(f"      🦴 Médula: {stats_medula['promedio']:.1f}")
        
        return resultado

    def mostrar_preview_rois(self, num_imagenes: int = 3, guardar_preview: bool = True,
                             ruta_preview: Optional[str] = None) -> None:
        """
        Muestra un preview de las ROIs: los `num_imagenes` ecos de menor TE, con
        las regiones dibujadas encima y la leyenda debajo de los paneles.

        Sólo dibuja: las máscaras las vuelve a construir con los mismos métodos
        que `procesar_imagen` y no toca ningún resultado.

        `ruta_preview`: guarda la figura ahí (JPEG) sin mostrarla. Es como se
        vuelve a dibujar la vista previa de un análisis ya guardado —misma
        figura que la del paso 2 del pipeline— sin repetir el análisis. Sin
        ella se guarda en la carpeta de imágenes, como siempre.
        """
        if not self.imagenes_info:
            self.cargar_imagenes()

        print(f"\n🖼️ Generando preview de ROIs...")

        num_mostrar = min(num_imagenes, len(self.imagenes_info))

        # Cuatro pulgadas por panel (una imagen de 256 px sale a 150 dpi con
        # holgura): la letra del título queda grande respecto del panel también
        # en la tarjeta de la web, que enseña los tres juntos.
        fig, axes = plt.subplots(1, num_mostrar, figsize=(4*num_mostrar, 4.5))
        if num_mostrar == 1:
            axes = [axes]
        
        for i in range(num_mostrar):
            info = self.imagenes_info[i]
            imagen_display = info['imagen']
            imagen_calculo = info.get('imagen_original', imagen_display)
            profundidad = info.get('profundidad_bits', 8)
            
            # Crear máscaras según modo (píxeles dispersos > poligonal > circular)
            if self.configuracion.pixeles_tejido:
                mascara_tejido = self.crear_mascara_pixeles(
                    imagen_calculo.shape, self.configuracion.pixeles_tejido
                )
            elif self.configuracion.poligono_tejido:
                mascara_tejido = self.crear_mascara_poligonal(
                    imagen_calculo.shape, self.configuracion.poligono_tejido
                )
            else:
                mascara_tejido = self.crear_mascara_circular(
                    imagen_calculo.shape,
                    self.configuracion.posicion_tejido,
                    self.configuracion.radio_tejido
                )

            # Mostrar imagen (versión normalizada)
            axes[i].imshow(imagen_display, cmap='gray')

            # Dibujar ROI (píxeles dispersos > polígono > círculo)
            from matplotlib.patches import Polygon as MplPolygon
            if self.configuracion.pixeles_tejido:
                xs_px = [int(p[0]) for p in self.configuracion.pixeles_tejido]
                ys_px = [int(p[1]) for p in self.configuracion.pixeles_tejido]
                axes[i].scatter(xs_px, ys_px, s=3, c='red', marker='s',
                                linewidths=0, label='Tejido (px)')
            elif self.configuracion.poligono_tejido:
                poly_t = MplPolygon(self.configuracion.poligono_tejido, closed=True,
                                    fill=False, color='red', linewidth=2, label='Tejido')
                axes[i].add_patch(poly_t)
            else:
                circle_tejido = plt.Circle(self.configuracion.posicion_tejido,
                                        self.configuracion.radio_tejido,
                                        fill=False, color='red', linewidth=2, label='Tejido')
                axes[i].add_patch(circle_tejido)

            if self.configuracion.poligono_ruido:
                poly_r = MplPolygon(self.configuracion.poligono_ruido, closed=True,
                                    fill=False, color='blue', linewidth=2, label='Ruido')
                axes[i].add_patch(poly_r)
            else:
                circle_ruido = plt.Circle(self.configuracion.posicion_ruido, 
                                        self.configuracion.radio_ruido, 
                                        fill=False, color='blue', linewidth=2, label='Ruido')
                axes[i].add_patch(circle_ruido)
            
            # Dibujar ROI Médula (Nuevo)
            if self.configuracion.poligono_medula:
                poly_m = MplPolygon(self.configuracion.poligono_medula, closed=True,
                                    fill=False, color='yellow', linewidth=2, label='Médula')
                axes[i].add_patch(poly_m)
            elif self.configuracion.posicion_medula:
                circle_medula = plt.Circle(self.configuracion.posicion_medula, 
                                        self.configuracion.radio_medula, 
                                        fill=False, color='yellow', linewidth=2, label='Médula')
                axes[i].add_patch(circle_medula)

            # Estadísticas con valores 16-bit reales
            stats_tejido = self.extraer_estadisticas_roi(imagen_calculo, mascara_tejido)
            te_text = f"TE: {info['te']:.1f} µs" if info['te'] else "TE: N/A"

            # Con cifras que se lean: la señal del NPY está en unidades físicas
            # (~1e-4) y sin decimales el título decía «ROI: 0±0». «(32-bit)» no
            # es una profundidad real (marca de dato en punto flotante): no se
            # pone.
            roi_text = (f"ROI: {_texto_valor_preview(stats_tejido['promedio'])}"
                        f"±{_texto_valor_preview(stats_tejido['desviacion_estandar'])}")
            if 8 < profundidad <= 16:
                roi_text += f" ({profundidad}-bit)"

            # Título corto, en dos líneas: una sola con todo mide casi lo que
            # el panel. Antes llevaba el nombre del archivo (~80 caracteres):
            # no cabía en el panel y los de los tres se pisaban de punta a punta.
            axes[i].set_title(f"{te_text}\n{roi_text}", fontsize=12.5)
            axes[i].axis('off')

        # Una sola leyenda, debajo de los paneles. Dentro del primero tapaba
        # parte de la imagen.
        handles, labels = axes[0].get_legend_handles_labels()
        if handles:
            fig.legend(handles, labels, loc="lower center", ncol=len(handles),
                       frameon=False, fontsize=12)
        fig.tight_layout(rect=(0, 0.07, 1, 1))

        if guardar_preview:
            from datetime import datetime
            if ruta_preview is None:
                preview_path = self.carpeta_imagenes / f"preview_rois_{self.configuracion.tipo_tejido}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            else:
                preview_path = Path(ruta_preview)
                preview_path.parent.mkdir(parents=True, exist_ok=True)
            fig.savefig(preview_path, dpi=150, bbox_inches='tight', format='jpg')
            print(f"   💾 Preview guardado: {preview_path}")

        if ruta_preview is None:
            plt.show()
        else:
            plt.close(fig)

    def extraer_te_desde_nombre(self, nombre_archivo: str) -> Optional[float]:
        """
        Extrae el valor de TE desde el nombre del archivo
        
        Args:
            nombre_archivo: Nombre del archivo
            
        Returns:
            Valor de TE en microsegundos o None si no se encuentra
        """
        # Patrones específicos para tu formato de archivos
        patrones = [
            # Patrón principal: _12345_US (valor entre guiones bajos antes de US)
            r'_(\d+)_US',  # meas_MID00027_FID01916_10000_US_raw_data_cs.png
            
            # Variaciones con US sin guión bajo después
            r'_(\d+)US[_\.]',  # _10000US_, _10000US.png
            r'_(\d+)US$',      # _10000US al final del nombre
            
            # Variaciones con diferentes separadores
            r'[-_](\d+)[-_]US',  # -10000-US, -10000_US, _10000-US
            r'(\d+)[-_]US',      # 10000-US, 10000_US
            
            # Variaciones con microsegundos explícitos
            r'_(\d+)us[_\.]',    # _10000us_, _10000us.png (minúsculas)
            r'_(\d+)μs[_\.]',    # _10000μs_, _10000μs.png (símbolo mu)
            r'_(\d+)micros[_\.]', # _10000micros_, _10000micros.png
            
            # Patrones con TE explícito
            r'[Tt][Ee][-_]?(\d+)[_\.]',  # TE-10000_, TE_10000., te10000.
            r'[Tt][Ee][-_]?(\d+)us',     # TE-10000us, TE_10000us
            r'[Tt][Ee][-_]?(\d+)US',     # TE-10000US, TE_10000US
            
            # Formatos con milisegundos (ms) - se convertirán a microsegundos
            r'_(\d+(?:\.\d+)?)ms[_\.]',  # _10.5ms_, _10ms.png
            r'[Tt][Ee][-_]?(\d+(?:\.\d+)?)ms', # TE-10.5ms, TE_10ms
        ]
        
        nombre_archivo_original = nombre_archivo
        nombre_lower = nombre_archivo.lower()
        
        for i, patron in enumerate(patrones):
            # Usar nombre original para patrones que distinguen mayúsculas/minúsculas
            if 'US' in patron and 'us' not in patron:
                texto_busqueda = nombre_archivo_original
            else:
                texto_busqueda = nombre_lower
            
            match = re.search(patron, texto_busqueda)
            if match:
                valor = float(match.group(1))
                patron_original = patron
                
                # Detectar unidades y convertir si es necesario
                unidades = "µs"  # Por defecto microsegundos
                
                # Identificar si el patrón contiene milisegundos
                if 'ms' in patron.lower() or 'ms' in match.group(0).lower():
                    valor *= 1000  # Convertir ms a µs
                    unidades = "µs (convertido de ms)"
                    print(f"   🔄 Conversión ms→µs: {match.group(1)}ms = {valor:.1f}µs")
                
                # Identificar tipo de patrón para mejor logging
                if i == 0:
                    tipo_patron = "principal (_valor_US)"
                elif 'TE' in patron or 'te' in patron:
                    tipo_patron = "TE explícito"
                elif 'ms' in patron:
                    tipo_patron = "milisegundos"
                elif 'us' in patron or 'μs' in patron:
                    tipo_patron = "microsegundos explícito"
                else:
                    tipo_patron = f"variación {i+1}"
                
                print(f"   ✅ TE extraído ({tipo_patron}): {valor:.1f} {unidades} de '{nombre_archivo}'")
                print(f"      🔍 Patrón usado: {patron_original}")
                print(f"      📝 Coincidencia: '{match.group(0)}'")
                
                return valor
        
        print(f"   ⚠️ No se pudo extraer TE de '{nombre_archivo}'")
        # Mostrar algunos caracteres del nombre para debug
        print(f"      Debug: '{nombre_archivo[:50]}...' si es muy largo")
        return None

    def crear_mascara_circular(self, imagen_shape: Tuple[int, int], 
                          centro: Tuple[int, int], radio: int) -> np.ndarray:
        """
        Crea una máscara circular para extraer ROI
        
        Args:
            imagen_shape: Forma de la imagen (height, width)
            centro: Centro del círculo (x, y)
            radio: Radio del círculo en píxeles
        
        Returns:
            np.ndarray: Máscara booleana
        """
        height, width = imagen_shape
        y, x = np.ogrid[:height, :width]
        
        # Crear máscara circular
        mask = (x - centro[0])**2 + (y - centro[1])**2 <= radio**2
        
        return mask

    def crear_mascara_pixeles(self, imagen_shape: Tuple[int, int], pixeles: List[Tuple[int, int]]) -> np.ndarray:
        """
        Crea una máscara booleana a partir de una lista de píxeles dispersos
        [(x, y), ...] (selección por decaimiento rápido). Los píxeles fuera de la
        imagen se ignoran silenciosamente.
        """
        height, width = imagen_shape[:2]
        mask = np.zeros((height, width), dtype=bool)
        for x, y in pixeles:
            xi, yi = int(x), int(y)
            if 0 <= xi < width and 0 <= yi < height:
                mask[yi, xi] = True
        return mask

    def crear_mascara_poligonal(self, imagen_shape: Tuple[int, int], puntos: List[Tuple[int, int]]) -> np.ndarray:
        """Crea una máscara booleana para una ROI poligonal libre."""
        height, width = imagen_shape
        mask = np.zeros((height, width), dtype=np.uint8)
        pts = np.array(puntos, dtype=np.int32)
        if pts.ndim != 2 or pts.shape[0] < 3:
            return mask.astype(bool)
        cv2.fillPoly(mask, [pts], 1)
        return mask.astype(bool)

    def extraer_estadisticas_roi(self, imagen: np.ndarray, mascara: np.ndarray) -> Dict:
        """
        Extrae estadísticas de una ROI usando la máscara
        
        Args:
            imagen: Imagen de entrada
            mascara: Máscara booleana para la ROI
        
        Returns:
            Dict: Diccionario con estadísticas
        """
        # Extraer píxeles de la ROI
        pixeles_roi = imagen[mascara]
        
        if len(pixeles_roi) == 0:
            return {
                'promedio': 0.0,
                'desviacion_estandar': 0.0,
                'mediana': 0.0,
                'min': 0.0,
                'max': 0.0,
                'num_pixeles': 0
            }
        
        return {
            'promedio': float(np.mean(pixeles_roi)),
            'desviacion_estandar': float(np.std(pixeles_roi, ddof=0)),  # ddof=0 para población completa
            'mediana': float(np.median(pixeles_roi)),
            'min': float(np.min(pixeles_roi)),
            'max': float(np.max(pixeles_roi)),
            'num_pixeles': len(pixeles_roi)
        }

    def procesar_todas_imagenes(self) -> None:
        """Procesa todas las imágenes cargadas"""
        if not self.imagenes_info:
            self.cargar_imagenes()
        
        print(f"\n🔬 Procesando {len(self.imagenes_info)} imágenes...")
        
        self.resultados = []
        for info_imagen in self.imagenes_info:
            try:
                resultado = self.procesar_imagen(info_imagen)
                self.resultados.append(resultado)
            except Exception as e:
                print(f"   ❌ Error procesando {info_imagen['nombre']}: {str(e)}")
        
        print(f"   ✅ {len(self.resultados)} imágenes procesadas exitosamente")
        
        # Análisis de variación
        if len(self.resultados) >= 3:
            df = pd.DataFrame(self.resultados)
            df_con_te = df[df['TE'] > 0].sort_values('TE')
            
            if len(df_con_te) >= 3:
                promedio_min = df_con_te['Promedio'].min()
                promedio_max = df_con_te['Promedio'].max()
                variacion_relativa = (promedio_max - promedio_min) / promedio_max * 100
                
                # Análisis de SNR
                snr_promedio = df_con_te['SNR'].mean()
                snr_min = df_con_te['SNR'].min()
                snr_max = df_con_te['SNR'].max()
                
                print(f"\n📊 ANÁLISIS DE VARIACIÓN:")
                print(f"   📉 Rango señal: {promedio_min:.1f} - {promedio_max:.1f}")
                print(f"   📈 Variación relativa: {variacion_relativa:.1f}%")
                print(f"   🔊 SNR promedio: {snr_promedio:.1f} dB (rango: {snr_min:.1f} - {snr_max:.1f})")
                
                # Interpretación de calidad
                if snr_promedio >= 25:
                    calidad_snr = "🏆 EXCELENTE"
                elif snr_promedio >= 20:
                    calidad_snr = "✅ MUY BUENA"
                elif snr_promedio >= 15:
                    calidad_snr = "👍 BUENA"
                else:
                    calidad_snr = "⚠️ MEJORABLE"
                
                print(f"   🎯 Calidad SNR: {calidad_snr}")
                
                if variacion_relativa < 5:
                    print(f"   ⚠️ ADVERTENCIA: Variación muy pequeña ({variacion_relativa:.1f}%)")
                    print(f"      💡 Esto puede indicar:")
                    print(f"         • ROI en zona sin decaimiento T2*")
                    print(f"         • Necesidad de ajustar posición ROI")
                    print(f"         • Verificar valores TE")
                elif variacion_relativa > 50:
                    print(f"   ✅ Excelente variación ({variacion_relativa:.1f}%) - curva T2* clara")
                else:
                    print(f"   ✅ Buena variación ({variacion_relativa:.1f}%) - datos prometedores")

    def guardar_excel(self, archivo_salida: str) -> None:
        """
        Guarda los resultados en formato Excel compatible con RelajacionTransversal
        
        Args:
            archivo_salida: Ruta del archivo Excel de salida
        """
        if not self.resultados:
            raise ValueError("No hay resultados para guardar. Ejecute procesar_todas_imagenes() primero.")
        
        # Crear DataFrame
        df = pd.DataFrame(self.resultados)
        
        # Ordenar por TE si está disponible
        if 'TE' in df.columns and df['TE'].notna().any():
            df = df.sort_values('TE')
        
        # Guardar Excel
        archivo_salida = Path(archivo_salida)
        archivo_salida.parent.mkdir(parents=True, exist_ok=True)
        
        with pd.ExcelWriter(archivo_salida, engine='openpyxl') as writer:
            # Hoja principal con datos
            df.to_excel(writer, sheet_name='Datos_T2_Star', index=False)
            
            # Hoja con configuración
            config_data = {
                'Parámetro': [
                    'Radio Tejido (px)', 'Posición Tejido X', 'Posición Tejido Y',
                    'Radio Ruido (px)', 'Posición Ruido X', 'Posición Ruido Y',
                    'Tipo Tejido', 'Número de Imágenes', 'Carpeta Origen'
                ],
                'Valor': [
                    self.configuracion.radio_tejido,
                    self.configuracion.posicion_tejido[0],
                    self.configuracion.posicion_tejido[1],
                    self.configuracion.radio_ruido,
                    self.configuracion.posicion_ruido[0],
                    self.configuracion.posicion_ruido[1],
                    self.configuracion.tipo_tejido,
                    len(self.resultados),
                    str(self.carpeta_imagenes)
                ]
            }
            
            df_config = pd.DataFrame(config_data)
            df_config.to_excel(writer, sheet_name='Configuración', index=False)
            
            # Hoja con estadísticas resumidas
            if len(self.resultados) > 0:
                stats_resumen = {
                    'Métrica': ['TE Min (µs)', 'TE Max (µs)', 'Promedio Min', 'Promedio Max', 
                               'SNR Promedio (dB)', 'SNR Ratio Promedio', 'STD Tejido Promedio', 'STD Ruido Promedio'],
                    'Valor': [
                        df['TE'].min() if df['TE'].notna().any() else 'N/A',
                        df['TE'].max() if df['TE'].notna().any() else 'N/A',
                        df['Promedio'].min(),
                        df['Promedio'].max(),
                        df['SNR'].mean(),
                        df['SNR_Ratio'].mean(),
                        df['STD Tejido'].mean(),
                        df['STD Ruido'].mean()
                    ]
                }
                
                df_stats = pd.DataFrame(stats_resumen)
                df_stats.to_excel(writer, sheet_name='Resumen_Estadísticas', index=False)
    
        print(f"💾 Archivo Excel guardado: {archivo_salida}")
        print(f"   📊 {len(self.resultados)} filas de datos")
        print(f"   📋 3 hojas: Datos_T2_Star, Configuración, Resumen_Estadísticas")
        print(f"   🆕 Columnas SNR: 'SNR' (dB) y 'SNR_Ratio' (lineal)")
    
    def configurar_interactivo(self) -> None:
        """Configuración interactiva de ROIs usando matplotlib"""
        print("🖱️ Modo interactivo para configurar ROIs")
        print("   Instrucciones:")
        print("   • Click izquierdo: Establecer centro de ROI tejido")
        print("   • Click derecho: Establecer centro de ROI ruido")
        print("   • 'q': Salir del modo interactivo")
        
        if not self.imagenes_info:
            self.cargar_imagenes()
        
        if not self.imagenes_info:
            print("❌ No hay imágenes para configurar")
            return
        
        # Usar la primera imagen para configuración
        imagen = self.imagenes_info[0]['imagen']
        
        self.modo_interactivo = True
        self.clicks_tejido = []
        self.clicks_ruido = []
        
        fig, ax = plt.subplots(figsize=(10, 10))
        ax.imshow(imagen, cmap='gray')
        ax.set_title("Click para configurar ROIs\nIzquierdo: Tejido (rojo) | Derecho: Ruido (azul)")
        
        def on_click(event):
            if event.inaxes != ax:
                return
            
            x, y = int(event.xdata), int(event.ydata)
            
            if event.button == 1:  # Click izquierdo - Tejido
                self.configuracion.posicion_tejido = (x, y)
                print(f"   🔴 ROI Tejido: ({x}, {y})")
                
                # Actualizar visualización
                ax.clear()
                ax.imshow(imagen, cmap='gray')
                
                circle_tejido = plt.Circle((x, y), self.configuracion.radio_tejido,
                                         fill=False, color='red', linewidth=2)
                ax.add_patch(circle_tejido)
                
                if hasattr(self, 'configuracion') and self.configuracion.posicion_ruido:
                    circle_ruido = plt.Circle(self.configuracion.posicion_ruido, 
                                            self.configuracion.radio_ruido,
                                            fill=False, color='blue', linewidth=2)
                    ax.add_patch(circle_ruido)
                
                ax.set_title("ROIs Configuradas | Presiona 'q' para salir")
                plt.draw()
                
            elif event.button == 3:  # Click derecho - Ruido
                self.configuracion.posicion_ruido = (x, y)
                print(f"   🔵 ROI Ruido: ({x}, {y})")
                
                # Actualizar visualización
                ax.clear()
                ax.imshow(imagen, cmap='gray')
                
                circle_ruido = plt.Circle((x, y), self.configuracion.radio_ruido,
                                        fill=False, color='blue', linewidth=2)
                ax.add_patch(circle_ruido)
                
                if hasattr(self, 'configuracion') and self.configuracion.posicion_tejido:
                    circle_tejido = plt.Circle(self.configuracion.posicion_tejido, 
                                             self.configuracion.radio_tejido,
                                             fill=False, color='red', linewidth=2)
                    ax.add_patch(circle_tejido)
                
                ax.set_title("ROIs Configuradas | Presiona 'q' para salir")
                plt.draw()
        
        def on_key(event):
            if event.key == 'q':
                plt.close(fig)
                self.modo_interactivo = False
                print("   ✅ Configuración interactiva completada")
        
        fig.canvas.mpl_connect('button_press_event', on_click)
        fig.canvas.mpl_connect('key_press_event', on_key)
        
        plt.show()

    def ejecutar_pipeline_completo(self, archivo_salida: str, mostrar_preview: bool = True) -> str:
        """
        Ejecuta el pipeline completo de extracción de ROI
        
        Args:
            archivo_salida: Ruta del archivo Excel de salida
            mostrar_preview: Si mostrar preview de las ROIs
            
        Returns:
            str: Ruta del archivo generado
        """
        try:
            print(f"\n🚀 INICIANDO PIPELINE COMPLETO DE EXTRACCIÓN ROI")
            print(f"{'='*60}")
            print(f"📁 Carpeta: {self.carpeta_imagenes}")
            print(f"💾 Archivo salida: {archivo_salida}")
            print(f"⚙️ Configuración: {self.configuracion}")
            
            # 1. Cargar imágenes
            print(f"\n📂 PASO 1: Cargando imágenes...")
            self.cargar_imagenes()
            
            if not self.imagenes_info:
                raise ValueError("No se encontraron imágenes válidas en la carpeta")
            
            print(f"✅ {len(self.imagenes_info)} imágenes cargadas")
            
            # 2. Mostrar preview si se solicita
            if mostrar_preview and len(self.imagenes_info) > 0:
                print(f"\n🔍 PASO 2: Generando preview de ROIs...")
                try:
                    self.mostrar_preview_rois(num_imagenes=min(3, len(self.imagenes_info)), 
                                            guardar_preview=True)
                except Exception as e:
                    print(f"⚠️ Error generando preview: {e}")
                    print("Continuando sin preview...")
            
            # 3. Procesar todas las imágenes
            print(f"\n🔬 PASO 3: Procesando todas las imágenes...")
            self.procesar_todas_imagenes()
            
            if not self.resultados:
                raise ValueError("No se procesaron imágenes exitosamente")
            
            # 4. Guardar resultados en Excel
            print(f"\n💾 PASO 4: Guardando resultados...")
            self.guardar_excel(archivo_salida)
            
            # 5. Análisis de calidad final
            print(f"\n📊 PASO 5: Análisis de calidad final...")
            self._analizar_calidad_final()
            
            print(f"\n✅ PIPELINE COMPLETADO EXITOSAMENTE")
            print(f"📄 Archivo generado: {archivo_salida}")
            print(f"🎯 {len(self.resultados)} imágenes procesadas")
            
            return archivo_salida
            
        except Exception as e:
            print(f"\n❌ ERROR EN PIPELINE: {e}")
            import traceback
            traceback.print_exc()
            raise

    def _analizar_calidad_final(self) -> None:
        """
        Análisis de calidad final de los datos extraídos
        """
        if not self.resultados:
            print("❌ No hay resultados para analizar")
            return
        
        df = pd.DataFrame(self.resultados)
        
        print(f"📋 RESUMEN DE CALIDAD:")
        print(f"   📊 Imágenes procesadas: {len(df)}")
        
        # Análisis de TE
        if 'TE' in df.columns:
            df_con_te = df[df['TE'] > 0]
            print(f"   🕒 Imágenes con TE válido: {len(df_con_te)}/{len(df)}")
            
            if len(df_con_te) > 0:
                te_min = df_con_te['TE'].min()
                te_max = df_con_te['TE'].max()
                te_count = df_con_te['TE'].nunique()
                print(f"   📈 Rango TE: {te_min:.1f} - {te_max:.1f} µs ({te_count} valores únicos)")
        
        # Análisis de señal
        if 'Promedio' in df.columns:
            signal_min = df['Promedio'].min()
            signal_max = df['Promedio'].max()
            signal_mean = df['Promedio'].mean()
            print(f"   📡 Rango señal: {signal_min:.1f} - {signal_max:.1f} (promedio: {signal_mean:.1f})")
            
            # Variación de señal
            if signal_max > signal_min:
                variacion = ((signal_max - signal_min) / signal_max) * 100
                print(f"   📊 Variación de señal: {variacion:.1f}%")
                
                if variacion < 10:
                    print(f"   ⚠️ ADVERTENCIA: Poca variación de señal")
                    print(f"      💡 Considera verificar:")
                    print(f"         • Posición de ROI (¿está en tejido con decaimiento T2*?)")
                    print(f"         • Valores TE correctos")
                    print(f"         • Tipo de tejido apropiado")
        
        # Análisis de SNR
        if 'SNR' in df.columns:
            snr_mean = df['SNR'].mean()
            snr_min = df['SNR'].min()
            snr_max = df['SNR'].max()
            print(f"   🔊 SNR promedio: {snr_mean:.1f} dB (rango: {snr_min:.1f} - {snr_max:.1f})")
            
            # Evaluación de calidad SNR
            if snr_mean >= 25:
                print(f"   🏆 Calidad SNR: EXCELENTE")
            elif snr_mean >= 20:
                print(f"   ✅ Calidad SNR: MUY BUENA")
            elif snr_mean >= 15:
                print(f"   👍 Calidad SNR: BUENA")
            elif snr_mean >= 10:
                print(f"   ⚠️ Calidad SNR: ACEPTABLE")
            else:
                print(f"   ❌ Calidad SNR: BAJA - Considera ajustar ROIs")
        
        # Recomendaciones finales
        print(f"\n💡 RECOMENDACIONES:")
        
        # Verificar si hay suficientes puntos para T2*
        te_validos = len(df[df['TE'] > 0]) if 'TE' in df.columns else 0
        if te_validos < 3:
            print(f"   ⚠️ Solo {te_validos} puntos con TE válido - mínimo recomendado: 5-8")
        elif te_validos >= 5:
            print(f"   ✅ {te_validos} puntos con TE - suficiente para análisis T2*")
        
        # Verificar distribución de TE
        if 'TE' in df.columns and len(df[df['TE'] > 0]) >= 3:
            df_te = df[df['TE'] > 0].sort_values('TE')
            te_spacing = df_te['TE'].diff().dropna()
            if len(te_spacing) > 0:
                spacing_cv = te_spacing.std() / te_spacing.mean()
                if spacing_cv > 0.5:
                    print(f"   ℹ️ Espaciado TE irregular - considera tiempos más uniformes")
                else:
                    print(f"   ✅ Espaciado TE adecuado para análisis")
        
        print(f"   🎯 Los datos están listos para análisis de relajación T2*")
        print(f"   📋 Usar el archivo Excel generado con RelajacionTransversal")
# Función de conveniencia para uso rápido
def extraer_roi_rapido(carpeta_imagenes: str, archivo_salida: str,
                      tipo_tejido: str = "tejido",
                      radio_tejido: int = 50, radio_ruido: int = 30, radio_medula: int = 30,
                      pos_tejido: Tuple[int, int] = (256, 256),
                      pos_ruido: Tuple[int, int] = (100, 100),
                      pos_medula: Optional[Tuple[int, int]] = None,
                      poligono_tejido: Optional[List[Tuple[int, int]]] = None,
                      poligono_ruido: Optional[List[Tuple[int, int]]] = None,
                      poligono_medula: Optional[List[Tuple[int, int]]] = None,
                      carpeta_ruido: Optional[str] = None) -> str:
    """
    Función de conveniencia para extracción rápida de ROI (incluyendo Médula).
    `carpeta_ruido`: imágenes SIN alinear donde medir la ROI de ruido (ver
    ExtractorROI.__init__); None mantiene el comportamiento anterior.
    """
    config = ConfiguracionROI(
        radio_tejido=radio_tejido,
        radio_ruido=radio_ruido,
        radio_medula=radio_medula,
        posicion_tejido=pos_tejido,
        posicion_ruido=pos_ruido,
        posicion_medula=pos_medula,
        tipo_tejido=tipo_tejido,
        poligono_tejido=poligono_tejido,
        poligono_ruido=poligono_ruido,
        poligono_medula=poligono_medula
    )

    extractor = ExtractorROI(carpeta_imagenes, config, carpeta_ruido=carpeta_ruido)
    return extractor.ejecutar_pipeline_completo(archivo_salida, mostrar_preview=True)
