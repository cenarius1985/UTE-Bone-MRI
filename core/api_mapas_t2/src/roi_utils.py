"""
Utilidades para manejo de ROI y visualización
"""
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import cv2
from pathlib import Path

def visualizar_multiple_rois_seleccionadas(imagen_path, rois_data, titulo="ROIs Seleccionadas", guardar=False):
    """
    Visualiza múltiples ROIs seleccionadas sobre la imagen mostrando SOLO los círculos calculados
    para mayor claridad.
    
    Args:
        imagen_path: Ruta a la imagen
        rois_data: Lista de diccionarios con 'nombre', 'centro', 'radio'
        titulo: Título del gráfico
        guardar: Si True, guarda la imagen
    """
    # Cargar imagen
    if str(imagen_path).lower().endswith('.png'):
        imagen = cv2.imread(str(imagen_path), cv2.IMREAD_UNCHANGED)
        if len(imagen.shape) == 3:
            imagen = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    else:
        print(f"⚠️ Formato de imagen no soportado: {imagen_path}")
        return
    
    # Crear figura
    fig, ax = plt.subplots(figsize=(12, 12))
    
    # Mostrar imagen
    if imagen.dtype == np.uint16:
        # Para 16-bit, usar rango completo para mantener consistencia visual global
        ax.imshow(imagen, cmap='gray', vmin=0, vmax=65535)
    else:
        ax.imshow(imagen, cmap='gray')
    
    # Mapa de colores estricto
    colores = {
        'TEJIDO': 'red',
        'RUIDO': 'blue',
        'MEDULA': 'yellow'
    }
    
    # Leyenda manual
    from matplotlib.lines import Line2D
    leyenda_elementos = []
    
    for roi_data in rois_data:
        nombre = roi_data['nombre'].upper() # Asegurar mayúsculas
        centro = roi_data['centro']
        radio = roi_data['radio']
        poligono = roi_data.get('poligono')
        
        # Color por defecto verde si no está en el mapa
        color = colores.get(nombre, 'green')
        
        # Dibujar polígono libre si está disponible
        if poligono:
            from matplotlib.patches import Polygon as MplPolygon
            poly = MplPolygon(poligono, closed=True, fill=False, color=color, linewidth=2,
                              label=f'{nombre} (Libre)')
            ax.add_patch(poly)
            
            # Etiqueta simple en el centroide aproximado
            cx = sum(p[0] for p in poligono) / len(poligono)
            cy = sum(p[1] for p in poligono) / len(poligono)
            
            ax.text(cx, cy, nombre, color=color, ha='center', va='center', 
                   fontsize=9, weight='bold', bbox=dict(boxstyle="round,pad=0.2", facecolor='black', alpha=0.6))
            
            leyenda_elementos.append(Line2D([0], [0], color=color, lw=2, label=f'{nombre} (Libre)'))

        else:
            # Dibujar círculo calculado (SOLO SI ES VÁLIDO)
            if centro is not None and radio is not None:
                circulo = Circle(centro, radio, 
                                fill=False, color=color, linewidth=2)
                ax.add_patch(circulo)
                
                # Etiqueta limpia encima del círculo
                ax.text(centro[0], centro[1] - radio - 5, 
                    f'{nombre}\nR={radio}',
                    color=color, ha='center', va='bottom', fontsize=9, weight='bold',
                    bbox=dict(boxstyle="round,pad=0.2", facecolor='black', alpha=0.6))
                
                leyenda_elementos.append(Line2D([0], [0], color=color, lw=2, label=f'{nombre} (R={radio})'))

    ax.set_title(f"{titulo}\n{Path(imagen_path).name}", fontsize=14)
    
    # Añadir leyenda si hay elementos
    if leyenda_elementos:
        ax.legend(handles=leyenda_elementos, loc='upper right')
        
    ax.axis('off') # Ocultar ejes para vista más limpia
    
    if guardar:
        nombre_archivo = f"roi_multiple_preview_{Path(imagen_path).stem}.png"
        plt.savefig(nombre_archivo, dpi=150, bbox_inches='tight', facecolor='black') # Fondo negro para contraste
        print(f"📊 Vista previa guardada: {nombre_archivo}")
    
    plt.show()
    
    return fig, ax


def visualizar_roi_seleccionada(imagen_path, pos_tejido, pos_ruido, radio_tejido, radio_ruido, 
                               titulo="ROI Seleccionada", guardar=False):
    """
    Visualiza las ROIs seleccionadas sobre la imagen
    
    Args:
        imagen_path: Ruta a la imagen
        pos_tejido: Tupla (x, y) del centro de la ROI de tejido
        pos_ruido: Tupla (x, y) del centro de la ROI de ruido
        radio_tejido: Radio de la ROI de tejido
        radio_ruido: Radio de la ROI de ruido
        titulo: Título del gráfico
        guardar: Si True, guarda la imagen
    """
    # Cargar imagen
    if str(imagen_path).lower().endswith('.png'):
        imagen = cv2.imread(str(imagen_path), cv2.IMREAD_UNCHANGED)
        if len(imagen.shape) == 3:
            imagen = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    else:
        print(f"⚠️ Formato de imagen no soportado: {imagen_path}")
        return
    
    # Crear figura
    fig, ax = plt.subplots(figsize=(12, 8))
    
    # Mostrar imagen
    if imagen.dtype == np.uint16:
        ax.imshow(imagen, cmap='gray', vmin=0, vmax=65535)
    else:
        ax.imshow(imagen, cmap='gray')
    
    # Agregar círculos ROI
    circulo_tejido = Circle(pos_tejido, radio_tejido, 
                           fill=False, color='red', linewidth=2, label='ROI Tejido')
    circulo_ruido = Circle(pos_ruido, radio_ruido, 
                          fill=False, color='blue', linewidth=2, label='ROI Ruido')
    
    ax.add_patch(circulo_tejido)
    ax.add_patch(circulo_ruido)
    
    # Agregar etiquetas con coordenadas
    ax.text(pos_tejido[0], pos_tejido[1] - radio_tejido - 15, 
           f'Tejido\n({pos_tejido[0]}, {pos_tejido[1]})\nR={radio_tejido}',
           color='red', ha='center', va='top', fontsize=10,
           bbox=dict(boxstyle="round,pad=0.3", facecolor='white', alpha=0.8))
    
    ax.text(pos_ruido[0], pos_ruido[1] - radio_ruido - 15,
           f'Ruido\n({pos_ruido[0]}, {pos_ruido[1]})\nR={radio_ruido}',
           color='blue', ha='center', va='top', fontsize=10,
           bbox=dict(boxstyle="round,pad=0.3", facecolor='white', alpha=0.8))
    
    ax.set_title(f"{titulo}\n{Path(imagen_path).name}", fontsize=14)
    ax.legend(loc='upper right')
    ax.axis('equal')
    
    if guardar:
        nombre_archivo = f"roi_preview_{Path(imagen_path).stem}.png"
        plt.savefig(nombre_archivo, dpi=150, bbox_inches='tight')
        print(f"📊 Vista previa guardada: {nombre_archivo}")
    
    plt.show()
    
    return fig, ax


def validar_roi_en_imagen(imagen_shape, pos_tejido, pos_ruido, radio_tejido, radio_ruido):
    """
    Valida que las ROIs estén completamente dentro de los límites de la imagen
    
    Args:
        imagen_shape: Tupla (height, width) de la imagen
        pos_tejido: Tupla (x, y) del centro de la ROI de tejido
        pos_ruido: Tupla (x, y) del centro de la ROI de ruido
        radio_tejido: Radio de la ROI de tejido
        radio_ruido: Radio de la ROI de ruido
    
    Returns:
        dict: Diccionario con información de validación
    """
    height, width = imagen_shape[:2]
    
    validacion = {
        'valida': True,
        'errores': [],
        'advertencias': []
    }
    
    # Validar ROI de tejido
    if (pos_tejido[0] - radio_tejido < 0 or 
        pos_tejido[0] + radio_tejido >= width or
        pos_tejido[1] - radio_tejido < 0 or 
        pos_tejido[1] + radio_tejido >= height):
        
        validacion['valida'] = False
        validacion['errores'].append(
            f"ROI de tejido fuera de límites: centro=({pos_tejido[0]}, {pos_tejido[1]}), "
            f"radio={radio_tejido}, imagen={width}x{height}"
        )
    
    # Validar ROI de ruido
    if (pos_ruido[0] - radio_ruido < 0 or 
        pos_ruido[0] + radio_ruido >= width or
        pos_ruido[1] - radio_ruido < 0 or 
        pos_ruido[1] + radio_ruido >= height):
        
        validacion['valida'] = False
        validacion['errores'].append(
            f"ROI de ruido fuera de límites: centro=({pos_ruido[0]}, {pos_ruido[1]}), "
            f"radio={radio_ruido}, imagen={width}x{height}"
        )
    
    # Verificar solapamiento entre ROIs
    distancia = np.sqrt((pos_tejido[0] - pos_ruido[0])**2 + (pos_tejido[1] - pos_ruido[1])**2)
    if distancia < (radio_tejido + radio_ruido):
        validacion['advertencias'].append(
            f"ROIs se solapan: distancia={distancia:.1f}, "
            f"suma_radios={radio_tejido + radio_ruido}"
        )
    
    return validacion


def ajustar_roi_automaticamente(imagen_shape, pos_tejido, pos_ruido, radio_tejido, radio_ruido):
    """
    Ajusta automáticamente las ROIs para que estén dentro de los límites de la imagen
    
    Returns:
        tuple: (pos_tejido_ajustada, pos_ruido_ajustada, radio_tejido_ajustado, radio_ruido_ajustado)
    """
    height, width = imagen_shape[:2]
    
    # Ajustar posición de tejido
    pos_tejido_ajust = list(pos_tejido)
    pos_tejido_ajust[0] = max(radio_tejido, min(width - radio_tejido - 1, pos_tejido[0]))
    pos_tejido_ajust[1] = max(radio_tejido, min(height - radio_tejido - 1, pos_tejido[1]))
    
    # Ajustar posición de ruido
    pos_ruido_ajust = list(pos_ruido)
    pos_ruido_ajust[0] = max(radio_ruido, min(width - radio_ruido - 1, pos_ruido[0]))
    pos_ruido_ajust[1] = max(radio_ruido, min(height - radio_ruido - 1, pos_ruido[1]))
    
    return tuple(pos_tejido_ajust), tuple(pos_ruido_ajust), radio_tejido, radio_ruido


def extraer_roi_circular(imagen, centro, radio):
    """
    Extrae una ROI circular de la imagen
    
    Args:
        imagen: Array numpy de la imagen
        centro: Tupla (x, y) del centro de la ROI
        radio: Radio de la ROI circular
    
    Returns:
        dict: Diccionario con píxeles de la ROI y máscara
    """
    height, width = imagen.shape[:2]
    
    # Crear máscara circular
    y, x = np.ogrid[:height, :width]
    mascara = (x - centro[0])**2 + (y - centro[1])**2 <= radio**2
    
    # Extraer píxeles
    pixeles_roi = imagen[mascara]
    
    return {
        'pixeles': pixeles_roi,
        'mascara': mascara,
        'centro': centro,
        'radio': radio,
        'num_pixeles': len(pixeles_roi)
    }


def comparar_rois(imagen_path, roi1_params, roi2_params, titulos=None):
    """
    Compara estadísticamente dos configuraciones de ROI
    
    Args:
        imagen_path: Ruta a la imagen
        roi1_params: Tupla (pos_tejido, pos_ruido, radio_tejido, radio_ruido) para ROI 1
        roi2_params: Tupla (pos_tejido, pos_ruido, radio_tejido, radio_ruido) para ROI 2
        titulos: Lista de títulos para las comparaciones
    """
    if titulos is None:
        titulos = ['ROI Configuración 1', 'ROI Configuración 2']
    
    # Cargar imagen
    imagen = cv2.imread(str(imagen_path), cv2.IMREAD_UNCHANGED)
    if len(imagen.shape) == 3:
        imagen = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    
    # Crear figura de comparación
    fig, axes = plt.subplots(1, 2, figsize=(16, 6))
    
    for i, (params, titulo) in enumerate(zip([roi1_params, roi2_params], titulos)):
        pos_tejido, pos_ruido, radio_tejido, radio_ruido = params
        
        # Mostrar imagen
        if imagen.dtype == np.uint16:
            axes[i].imshow(imagen, cmap='gray', vmin=0, vmax=65535)
        else:
            axes[i].imshow(imagen, cmap='gray')
        
        # Agregar ROIs
        circulo_tejido = Circle(pos_tejido, radio_tejido, 
                               fill=False, color='red', linewidth=2)
        circulo_ruido = Circle(pos_ruido, radio_ruido, 
                              fill=False, color='blue', linewidth=2)
        
        axes[i].add_patch(circulo_tejido)
        axes[i].add_patch(circulo_ruido)
        axes[i].set_title(titulo)
        axes[i].axis('equal')
        
        # Calcular estadísticas
        roi_tejido = extraer_roi_circular(imagen, pos_tejido, radio_tejido)
        roi_ruido = extraer_roi_circular(imagen, pos_ruido, radio_ruido)
        
        # Mostrar estadísticas
        stats_text = f"""Tejido:
Mean: {np.mean(roi_tejido['pixeles']):.1f}
Std: {np.std(roi_tejido['pixeles']):.1f}
Píxeles: {roi_tejido['num_pixeles']}

Ruido:
Mean: {np.mean(roi_ruido['pixeles']):.1f}
Std: {np.std(roi_ruido['pixeles']):.1f}
Píxeles: {roi_ruido['num_pixeles']}"""
        
        axes[i].text(0.02, 0.98, stats_text, transform=axes[i].transAxes,
                    verticalalignment='top', fontsize=9,
                    bbox=dict(boxstyle="round,pad=0.3", facecolor='white', alpha=0.8))
    
    plt.tight_layout()
    plt.show()
    
    return fig
