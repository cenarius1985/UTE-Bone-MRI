"""
Selector de ROI interactivo para imágenes PNG y DICOM
- Modo circular (clic y arrastre)
- Modo libre (dibujo a mano alzada)
- Zoom con rueda del mouse y reinicio de vista
"""
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon
import matplotlib.widgets as widgets
from pathlib import Path
import cv2

try:
    import pydicom
    PYDICOM_DISPONIBLE = True
except ImportError:
    PYDICOM_DISPONIBLE = False
    print("⚠️ pydicom no disponible. Solo se podrán cargar imágenes PNG.")


class SelectorROI:
    """
    Clase para seleccionar una ROI de forma interactiva en una imagen
    Soporta modo CIRCULAR y modo LIBRE (mano alzada), y zoom.
    """
    def __init__(self, imagen, titulo="Selecciona ROI"):
        self.imagen = imagen
        self.fig, self.ax = plt.subplots(figsize=(10, 8))
        self.titulo = titulo

        # Estado ROI
        self.roi_coords = None  # CIRCULAR: (centro_x, centro_y, radio) | LIBRE: [(x,y), ...]
        self.roi_tipo = 'circular'
        self.roi_seleccionada = False

        # Elementos gráficos
        self.circle = None
        self.freehand_line = None
        self.freehand_poly = None

        # Estado de interacción
        self.press = None
        self.centro = None
        self.drawing = False
        self.freehand_points = []
        self.pan_start = None  # (xdata, ydata, xlim, ylim)

        # Configurar la imagen
        im = self.ax.imshow(imagen, cmap='gray')
        self.ax.set_title(
            f"{titulo}\nModo: CIRCULAR (clic centro, arrastrar radio). Rueda=Zoom"
        )
        # Guardar límites iniciales para reset
        self.initial_xlim = self.ax.get_xlim()
        self.initial_ylim = self.ax.get_ylim()

        # Conectar eventos del mouse
        self.fig.canvas.mpl_connect('button_press_event', self.on_press)
        self.fig.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self.fig.canvas.mpl_connect('button_release_event', self.on_release)
        self.fig.canvas.mpl_connect('scroll_event', self.on_scroll)

        # Botón para confirmar selección
        ax_button = plt.axes([0.75, 0.01, 0.22, 0.05])
        self.button = widgets.Button(ax_button, 'Confirmar ROI')
        self.button.on_clicked(self.confirmar_roi)

        # Selector de modo
        ax_radio = plt.axes([0.02, 0.01, 0.30, 0.08])
        self.radio = widgets.RadioButtons(ax_radio, ('ROI Circular', 'ROI Libre'))
        self.radio.on_clicked(self.cambiar_modo)

        # Botón reset zoom
        ax_reset = plt.axes([0.35, 0.01, 0.18, 0.05])
        self.reset_btn = widgets.Button(ax_reset, 'Reset Zoom')
        self.reset_btn.on_clicked(self.reset_zoom)
        
    def on_press(self, event):
        if event.inaxes != self.ax:
            return

        # Panning con botón derecho
        if event.button == 3:  # botón derecho
            self.pan_start = (event.xdata, event.ydata, self.ax.get_xlim(), self.ax.get_ylim())
            return

        if self.roi_tipo == 'circular':
            # Primer clic define el centro del círculo
            self.centro = (event.xdata, event.ydata)
            self.press = (event.xdata, event.ydata)
        else:
            # Iniciar dibujo libre con botón izquierdo
            if event.button == 1:
                self.drawing = True
                self.freehand_points = [(event.xdata, event.ydata)]
                # eliminar previos
                if self.freehand_line:
                    self.freehand_line.remove()
                    self.freehand_line = None
                if self.freehand_poly:
                    self.freehand_poly.remove()
                    self.freehand_poly = None
                # crear línea
                self.freehand_line, = self.ax.plot([event.xdata], [event.ydata],
                                                    color='yellow', linewidth=2)
        
    def on_motion(self, event):
        if event.inaxes != self.ax:
            return

        # Panning con botón derecho
        if self.pan_start is not None and event.button == 3:
            x0, y0, (xlim0, xlim1), (ylim0, ylim1) = (
                self.pan_start[0], self.pan_start[1], *self.pan_start[2:4]
            )
            dx = event.xdata - x0
            dy = event.ydata - y0
            self.ax.set_xlim(xlim0 - dx, xlim1 - dx)
            self.ax.set_ylim(ylim0 - dy, ylim1 - dy)
            self.fig.canvas.draw_idle()
            return

        if self.roi_tipo == 'circular':
            if self.press is None or self.centro is None:
                return
            # Eliminar círculo anterior si existe
            if self.circle:
                self.circle.remove()
            # Calcular radio
            centro_x, centro_y = self.centro
            radio = np.sqrt((event.xdata - centro_x)**2 + (event.ydata - centro_y)**2)
            # Crear nuevo círculo
            self.circle = Circle((centro_x, centro_y), radio,
                                 linewidth=2, edgecolor='red', facecolor='none')
            self.ax.add_patch(self.circle)
            self.fig.canvas.draw_idle()
        else:
            if not self.drawing:
                return
            # Dibujo libre: agregar punto y actualizar línea
            self.freehand_points.append((event.xdata, event.ydata))
            xs, ys = zip(*self.freehand_points)
            if self.freehand_line:
                self.freehand_line.set_data(xs, ys)
            else:
                self.freehand_line, = self.ax.plot(xs, ys, color='yellow', linewidth=2)
            self.fig.canvas.draw_idle()
        
    def on_release(self, event):
        if event.inaxes != self.ax:
            return

        # Finalizar panning
        if self.pan_start is not None and event.button == 3:
            self.pan_start = None
            return

        if self.roi_tipo == 'circular':
            if self.press is None or self.centro is None:
                return
            # Calcular radio final
            centro_x, centro_y = self.centro
            radio = np.sqrt((event.xdata - centro_x)**2 + (event.ydata - centro_y)**2)
            # Limitar dentro de imagen
            centro_x = max(radio, min(self.imagen.shape[1] - radio, centro_x))
            centro_y = max(radio, min(self.imagen.shape[0] - radio, centro_y))
            max_radio_x = min(centro_x, self.imagen.shape[1] - centro_x)
            max_radio_y = min(centro_y, self.imagen.shape[0] - centro_y)
            radio = min(radio, max_radio_x, max_radio_y)
            # Guardar
            self.roi_coords = (int(centro_x), int(centro_y), int(radio))
            self.press = None
            # Redibujar círculo final
            if self.circle:
                self.circle.remove()
            self.circle = Circle((centro_x, centro_y), radio,
                                 linewidth=2, edgecolor='lime', facecolor='none')
            self.ax.add_patch(self.circle)
            self.fig.canvas.draw_idle()
            print(f"ROI CIRCULAR: centro=({int(centro_x)}, {int(centro_y)}), radio={int(radio)}")
        else:
            # Finalizar dibujo libre
            if self.drawing:
                self.drawing = False
                # Cerrar polígono
                if len(self.freehand_points) > 2:
                    xs, ys = zip(*self.freehand_points)
                    # Dibujar polígono
                    if self.freehand_poly:
                        self.freehand_poly.remove()
                    self.freehand_poly = Polygon(self.freehand_points, closed=True,
                                                 fill=False, edgecolor='lime', linewidth=2)
                    self.ax.add_patch(self.freehand_poly)
                    self.fig.canvas.draw_idle()
                    # Guardar puntos como ROI
                    # Convertir a enteros y limitar a bordes
                    pts = []
                    h, w = self.imagen.shape[:2]
                    for x, y in self.freehand_points:
                        xi = int(np.clip(x, 0, w-1))
                        yi = int(np.clip(y, 0, h-1))
                        pts.append((xi, yi))
                    self.roi_coords = pts
                    print(f"ROI LIBRE: {len(pts)} puntos")
                else:
                    print("⚠️ ROI libre demasiado corta. Dibuja una figura cerrada.")
        
    def confirmar_roi(self, event):
        if self.roi_coords:
            self.roi_seleccionada = True
            plt.close(self.fig)
        else:
            print("⚠️ Por favor, selecciona una ROI primero")

    def cambiar_modo(self, label):
        nuevo_modo = 'circular' if 'Circular' in label else 'libre'
        if nuevo_modo != self.roi_tipo:
            self.roi_tipo = nuevo_modo
            # Limpiar dibujos anteriores
            if self.circle:
                self.circle.remove()
                self.circle = None
            if self.freehand_line:
                self.freehand_line.remove()
                self.freehand_line = None
            if self.freehand_poly:
                self.freehand_poly.remove()
                self.freehand_poly = None
            self.roi_coords = None
            modo_desc = 'CIRCULAR (clic centro, arrastra radio)' if self.roi_tipo == 'circular' else 'LIBRE (mantén clic y dibuja)'
            self.ax.set_title(f"{self.titulo}\nModo: {modo_desc}. Rueda=Zoom")
            self.fig.canvas.draw_idle()

    def on_scroll(self, event):
        # Zoom centrado en el punto del evento
        if event.inaxes != self.ax or event.xdata is None or event.ydata is None:
            return
        # Factor
        factor = 1.2 if event.button == 'down' else (1/1.2)
        xlim = self.ax.get_xlim()
        ylim = self.ax.get_ylim()
        x_min = event.xdata - (event.xdata - xlim[0]) * factor
        x_max = event.xdata + (xlim[1] - event.xdata) * factor
        y_min = event.ydata - (event.ydata - ylim[0]) * factor
        y_max = event.ydata + (ylim[1] - event.ydata) * factor
        # Limitar a tamaño imagen
        h, w = self.imagen.shape[:2]
        x_min = max(-0.5, x_min)
        y_min = max(-0.5, y_min)
        x_max = min(w-0.5, x_max)
        y_max = min(h-0.5, y_max)
        self.ax.set_xlim(x_min, x_max)
        self.ax.set_ylim(y_min, y_max)
        self.fig.canvas.draw_idle()

    def reset_zoom(self, event):
        self.ax.set_xlim(self.initial_xlim)
        self.ax.set_ylim(self.initial_ylim)
        self.fig.canvas.draw_idle()

    def obtener_roi(self):
        plt.show()
        if self.roi_seleccionada:
            return {'tipo': self.roi_tipo, 'coordenadas': self.roi_coords}
        return None


def cargar_imagen(archivo_path):
    """
    Carga una imagen desde archivo (PNG, DICOM, etc.)
    
    Returns:
        numpy.ndarray: Array de la imagen
    """
    archivo_path = Path(archivo_path)
    
    try:
        # Intentar cargar como PNG primero
        if archivo_path.suffix.lower() in ['.png', '.jpg', '.jpeg', '.tiff', '.bmp']:
            imagen = cv2.imread(str(archivo_path), cv2.IMREAD_UNCHANGED)
            if imagen is not None:
                # Si es color, convertir a escala de grises
                if len(imagen.shape) == 3:
                    imagen = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
                print(f"📷 Imagen PNG cargada: {archivo_path.name}, forma: {imagen.shape}, dtype: {imagen.dtype}")
                return imagen
        
        # Intentar cargar como DICOM
        if PYDICOM_DISPONIBLE and archivo_path.suffix.lower() in ['.dcm', '.dicom', '']:
            dcm = pydicom.dcmread(archivo_path)
            imagen = dcm.pixel_array
            print(f"🏥 Imagen DICOM cargada: {archivo_path.name}, forma: {imagen.shape}, dtype: {imagen.dtype}")
            
            # Manejar imágenes con múltiples dimensiones
            if len(imagen.shape) > 2:
                print(f"📋 Imagen con múltiples dimensiones: {imagen.shape}")
                slice_index = 0
                if imagen.shape[0] > slice_index:
                    imagen = imagen[slice_index]
                    print(f"📋 Usando slice {slice_index}")
                else:
                    imagen = imagen[-1]
                    print(f"📋 Usando último slice disponible")
            
            return imagen
            
    except Exception as e:
        print(f"❌ Error al cargar {archivo_path}: {e}")
        return None
    
    print(f"❌ No se pudo cargar el archivo: {archivo_path}")
    return None


def seleccionar_roi_imagen_referencia(archivos_imagenes):
    """
    Permite al usuario seleccionar una ROI usando la primera imagen como referencia
    Soporta tanto archivos PNG como DICOM
    """
    if not archivos_imagenes:
        print("❌ No hay archivos de imagen disponibles")
        return None
        
    try:
        # Usar el primer archivo como imagen de referencia
        primer_archivo = archivos_imagenes[0]
        imagen_ref = cargar_imagen(primer_archivo)
        
        if imagen_ref is None:
            print(f"❌ No se pudo cargar la imagen de referencia: {primer_archivo}")
            return None
        
        print(f"📋 Usando {Path(primer_archivo).name} como imagen de referencia para seleccionar ROI")
        print(f"📐 Dimensiones de imagen: {imagen_ref.shape}")
        print("🖱️ Instrucciones:")
        print("   - Usa la RUEDA del mouse para ZOOM. 'Reset Zoom' para volver.")
        print("   - Modo CIRCULAR: clic centro y arrastra para el radio.")
        print("   - Modo LIBRE: selecciona en la izquierda 'ROI Libre' y dibuja manteniendo clic.")

        selector = SelectorROI(imagen_ref, f"Imagen de referencia: {Path(primer_archivo).name}")
        roi = selector.obtener_roi()

        if roi:
            if roi['tipo'] == 'circular':
                cx, cy, r = roi['coordenadas']
                print(f"✅ ROI circular seleccionada: centro=({cx}, {cy}), radio={r}")
                return roi['coordenadas']
            else:
                pts = roi['coordenadas']
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                x_min, x_max = max(0, min(xs)), min(imagen_ref.shape[1], max(xs))
                y_min, y_max = max(0, min(ys)), min(imagen_ref.shape[0], max(ys))
                print(f"✅ ROI libre seleccionada: {len(pts)} puntos → rectángulo=({x_min}, {y_min}, {x_max}, {y_max})")
                return (x_min, y_min, x_max, y_max)
        else:
            print("❌ No se seleccionó ninguna ROI")
            return None
            
    except Exception as e:
        print(f"❌ Error al cargar la imagen de referencia: {e}")
        return None


def seleccionar_multiples_rois(archivos_imagenes, nombres_rois=None):
    """
    Permite al usuario seleccionar múltiples ROIs usando la primera imagen como referencia
    """
    if not archivos_imagenes:
        print("❌ No hay archivos de imagen disponibles")
        return []
        
    if nombres_rois is None:
        nombres_rois = ["ROI"]
        
    try:
        # Usar el primer archivo como imagen de referencia
        primer_archivo = archivos_imagenes[0]
        imagen_ref = cargar_imagen(primer_archivo)
        
        if imagen_ref is None:
            print(f"❌ No se pudo cargar la imagen de referencia: {primer_archivo}")
            return []
        
        print(f"📋 Usando {Path(primer_archivo).name} como imagen de referencia")
        print(f"📐 Dimensiones de imagen: {imagen_ref.shape}")
        
        rois_seleccionadas = []
        
        for i, nombre_roi in enumerate(nombres_rois):
            print(f"\n🎯 Seleccionando ROI {i+1}/{len(nombres_rois)}: {nombre_roi}")
            print("🖱️ Instrucciones:")
            print("   - RUEDA: Zoom. 'Reset Zoom' para volver.")
            print("   - CIRCULAR: clic centro y arrastra radio.")
            print("   - LIBRE: elige 'ROI Libre' y dibuja manteniendo clic.")

            selector = SelectorROI(imagen_ref, f"ROI {i+1}: {nombre_roi}")
            roi = selector.obtener_roi()

            if roi:
                if roi['tipo'] == 'circular':
                    centro_x, centro_y, radio = roi['coordenadas']
                    x_min = max(0, centro_x - radio)
                    y_min = max(0, centro_y - radio)
                    x_max = min(imagen_ref.shape[1], centro_x + radio)
                    y_max = min(imagen_ref.shape[0], centro_y + radio)

                    print(f"✅ ROI {nombre_roi} seleccionada: círculo=({centro_x}, {centro_y}, {radio}) → rectángulo=({x_min}, {y_min}, {x_max}, {y_max})")
                    rois_seleccionadas.append({
                        'nombre': nombre_roi,
                        'coordenadas': (x_min, y_min, x_max, y_max),
                        'coordenadas_circulares': roi['coordenadas'],
                        'tipo': 'circular'
                    })
                else:
                    pts = roi['coordenadas']
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    x_min, x_max = max(0, min(xs)), min(imagen_ref.shape[1], max(xs))
                    y_min, y_max = max(0, min(ys)), min(imagen_ref.shape[0], max(ys))
                    print(f"✅ ROI {nombre_roi} seleccionada: libre={len(pts)} puntos → rectángulo=({x_min}, {y_min}, {x_max}, {y_max})")
                    rois_seleccionadas.append({
                        'nombre': nombre_roi,
                        'coordenadas': (x_min, y_min, x_max, y_max),
                        'coordenadas_libres': pts,
                        'tipo': 'libre'
                    })
            else:
                print(f"❌ No se seleccionó ROI para {nombre_roi}")
                return []  # Si no se selecciona una ROI, cancelar todo el proceso
                
        return rois_seleccionadas
            
    except Exception as e:
        print(f"❌ Error al cargar la imagen de referencia: {e}")
        return []

