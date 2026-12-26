import os
import matplotlib.pyplot as plt
from matplotlib.patches import Circle
import cv2
import numpy as np
from pathlib import Path

class VisualizadorROI:
    """
    Clase para visualizar ROIs con valores ingresados manualmente
    """
    
    def __init__(self, carpeta_imagenes=None, tejido_x=256, tejido_y=256, ruido_x=100, ruido_y=100, 
                 radio_tejido=50, radio_ruido=30):
        """
        Inicializa el visualizador de ROIs y opcionalmente visualiza directamente
        COMPATIBLE CON main.py - Funciona como función que retorna valores de desempaquetado
        
        Args:
            carpeta_imagenes: Ruta de la carpeta con las imágenes
            tejido_x: Coordenada X del tejido
            tejido_y: Coordenada Y del tejido
            ruido_x: Coordenada X del ruido
            ruido_y: Coordenada Y del ruido
            radio_tejido: Radio del círculo de tejido
            radio_ruido: Radio del círculo de ruido
        """
        # Guardar valores
        self.tejido_x = tejido_x
        self.tejido_y = tejido_y
        self.ruido_x = ruido_x
        self.ruido_y = ruido_y
        self.radio_tejido = radio_tejido
        self.radio_ruido = radio_ruido
        
        # Si se proporciona carpeta_imagenes, NO convertir automáticamente
        # Se asume que las imágenes ya vienen en el formato correcto (16 bits)
        if carpeta_imagenes is not None:
            # self.convertir_a_16_bits(carpeta_imagenes)  <-- DESHABILITADO para evitar reescalado no deseado
            
            self.visualizar_roi_manual(
                pos_tejido=(tejido_x, tejido_y),
                pos_ruido=(ruido_x, ruido_y),
                radio_tejido=radio_tejido,
                radio_ruido=radio_ruido,
                carpeta_imagenes=carpeta_imagenes
            )
        else:
            print("✅ Visualizador manual de ROIs cargado")
            print("\n💻 COMANDOS SIMPLES:")
            print("1. ver_mis_roi(300, 200, 150, 350) - Cambiar posiciones")
            print("2. ver_mis_roi(256, 256, 100, 100, 60, 40) - Cambiar posiciones y radios") 
            print("3. visualizar_roi_manual((200,200), (350,350)) - Usar tuplas")
            print("4. probar_diferentes_posiciones() - Ver varios ejemplos")
            print("\n🎯 EJEMPLOS RÁPIDOS:")
            print("• ver_mis_roi()  # Valores por defecto")
            print("• ver_mis_roi(200, 300, 400, 150)  # Solo cambiar posiciones")
            print("• ver_mis_roi(256, 256, 100, 100, 75, 45)  # Cambiar todo")
    
    def convertir_a_16_bits(self, carpeta_imagenes):
        """
        Convierte todas las imágenes PNG en una carpeta a 16 bits.
        
        Args:
            carpeta_imagenes: Ruta de la carpeta que contiene las imágenes PNG.
        """
        archivos_png = [f for f in os.listdir(carpeta_imagenes) if f.endswith('.png')]
        
        if not archivos_png:
            print("No se encontraron archivos PNG en la carpeta especificada.")
            return
        
        for archivo in archivos_png:
            ruta_archivo = os.path.join(carpeta_imagenes, archivo)
            
            # Leer imagen
            img = cv2.imread(ruta_archivo, cv2.IMREAD_UNCHANGED)
            
            # Verificar si la imagen es de 8 bits
            if img.dtype == np.uint8:
                # Convertir a 16 bits
                img_16_bits = (img.astype(np.uint16) * 256)  # Escalar a 16 bits
                
                # Guardar imagen convertida
                cv2.imwrite(ruta_archivo, img_16_bits)
                print(f"Convertido {archivo} a 16 bits.")
            else:
                print(f"{archivo} ya está en un formato diferente de 8 bits, no se convierte.")
        print("Conversión completada.")
    
    def __iter__(self):
        """
        Permite usar la clase como función que retorna tupla desempaquetable
        COMPATIBLE CON main.py: pos_tejido, pos_ruido, radio_tejido, radio_ruido = VisualizadorROI(...)
        """
        pos_tejido = (self.tejido_x, self.tejido_y)
        pos_ruido = (self.ruido_x, self.ruido_y)
        return iter([pos_tejido, pos_ruido, self.radio_tejido, self.radio_ruido])
    
    def obtener_valores(self):
        """
        Retorna los valores para desempaquetado manual
        Returns: (pos_tejido, pos_ruido, radio_tejido, radio_ruido)
        """
        pos_tejido = (self.tejido_x, self.tejido_y)
        pos_ruido = (self.ruido_x, self.ruido_y)
        return pos_tejido, pos_ruido, self.radio_tejido, self.radio_ruido
    
    def visualizar_roi_manual(self, pos_tejido=(256, 256), pos_ruido=(100, 100), 
                             radio_tejido=50, radio_ruido=30, carpeta_imagenes=None):
        """
        Visualiza ROIs con valores ingresados manualmente
        
        Args:
            pos_tejido: Tupla (x, y) para posición del tejido
            pos_ruido: Tupla (x, y) para posición del ruido  
            radio_tejido: Radio del círculo de tejido
            radio_ruido: Radio del círculo de ruido
            carpeta_imagenes: Ruta de la carpeta con las imágenes
        """
        
        if carpeta_imagenes is None:
            print("❌ Error: Debe especificar la carpeta de imágenes")
            return
        
        # Buscar primera imagen
        archivos_png = sorted(list(Path(carpeta_imagenes).glob("*.png")))
        if not archivos_png:
            print("❌ No hay archivos PNG")
            return
        
        print(f"📸 Visualizando en: {archivos_png[0].name}")
        
        # Cargar imagen
        img = cv2.imread(str(archivos_png[0]), cv2.IMREAD_GRAYSCALE)
        
        # Crear visualización
        plt.figure(figsize=(12, 8))
        plt.imshow(img, cmap='gray')
        
        # Dibujar ROI de tejido (verde)
        circle_tejido = Circle(pos_tejido, radio_tejido, 
                              fill=False, 
                              color='lime', 
                              linewidth=4, 
                              alpha=0.8,
                              label=f'Tejido: {pos_tejido}')
        plt.gca().add_patch(circle_tejido)
        
        # Dibujar ROI de ruido (rojo)
        circle_ruido = Circle(pos_ruido, radio_ruido, 
                             fill=False, 
                             color='red', 
                             linewidth=4, 
                             alpha=0.8,
                             label=f'Ruido: {pos_ruido}')
        plt.gca().add_patch(circle_ruido)
        
        # Título y etiquetas
        plt.title(f'🎯 ROIs Configuradas\n🟢 Tejido: {pos_tejido} (r={radio_tejido}) | 🔴 Ruido: {pos_ruido} (r={radio_ruido})', 
                  fontsize=14, fontweight='bold')
        plt.legend(loc='upper right')
        plt.xlabel('X (píxeles)')
        plt.ylabel('Y (píxeles)')
        
        # Agregar texto con coordenadas en la imagen
        plt.text(10, 30, f'🟢 Tejido: ({pos_tejido[0]}, {pos_tejido[1]})', 
                 fontsize=12, color='lime', fontweight='bold',
                 bbox=dict(boxstyle='round', facecolor='black', alpha=0.7))
        
        plt.text(10, 60, f'🔴 Ruido: ({pos_ruido[0]}, {pos_ruido[1]})', 
                 fontsize=12, color='red', fontweight='bold',
                 bbox=dict(boxstyle='round', facecolor='black', alpha=0.7))
        
        plt.tight_layout()
        plt.show()
        
        # Mostrar parámetros en consola
        print("\n📋 PARÁMETROS CONFIGURADOS:")
        print(f"pos_tejido={pos_tejido},")
        print(f"pos_ruido={pos_ruido},")
        print(f"radio_tejido={radio_tejido},")
        print(f"radio_ruido={radio_ruido}")
        
        # Verificar si las ROIs están dentro de la imagen
        h, w = img.shape
        print(f"\n📐 VALIDACIÓN:")
        print(f"Dimensiones imagen: {w} x {h}")
        
        # Validar tejido
        if (pos_tejido[0] + radio_tejido < w and pos_tejido[1] + radio_tejido < h and
            pos_tejido[0] - radio_tejido > 0 and pos_tejido[1] - radio_tejido > 0):
            print("✅ ROI Tejido: Dentro de límites")
        else:
            print("⚠️ ROI Tejido: Fuera de límites de imagen")
        
        # Validar ruido
        if (pos_ruido[0] + radio_ruido < w and pos_ruido[1] + radio_ruido < h and
            pos_ruido[0] - radio_ruido > 0 and pos_ruido[1] - radio_ruido > 0):
            print("✅ ROI Ruido: Dentro de límites")
        else:
            print("⚠️ ROI Ruido: Fuera de límites de imagen")

    def probar_diferentes_posiciones(self):
        """
        Función para probar diferentes posiciones fácilmente
        """
        print("🔬 PROBANDO DIFERENTES POSICIONES")
        print("=" * 40)
        
        # Posiciones de ejemplo para probar
        posiciones_ejemplo = [
            {"pos_tejido": (256, 256), "pos_ruido": (100, 100), "nombre": "Originales"},
            {"pos_tejido": (200, 200), "pos_ruido": (350, 350), "nombre": "Centrado vs Esquina"},
            {"pos_tejido": (150, 300), "pos_ruido": (400, 150), "nombre": "Diagonales"},
            {"pos_tejido": (300, 250), "pos_ruido": (100, 250), "nombre": "Horizontales"}
        ]
        
        for i, config in enumerate(posiciones_ejemplo):
            print(f"\n📍 Configuración {i+1}: {config['nombre']}")
            self.visualizar_roi_manual(config["pos_tejido"], config["pos_ruido"])

    def ver_mis_roi(self, carpeta_imagenes, tejido_x=256, tejido_y=256, ruido_x=100, ruido_y=100, 
                    radio_tejido=5, radio_ruido=30):
        """
        Función súper simple para ver tus ROIs
        
        Ejemplo de uso:
        ver_mis_roi(300, 200, 150, 350)  # Cambiar posiciones
        ver_mis_roi(256, 256, 100, 100, 60, 40)  # Cambiar posiciones y radios
        """
        print(f"🎯 Visualizando ROIs personalizadas:")
        print(f"🟢 Tejido: ({tejido_x}, {tejido_y}) radio {radio_tejido}")
        print(f"🔴 Ruido: ({ruido_x}, {ruido_y}) radio {radio_ruido}")
        
        self.visualizar_roi_manual(
            pos_tejido=(tejido_x, tejido_y),
            pos_ruido=(ruido_x, ruido_y),
            radio_tejido=radio_tejido,
            radio_ruido=radio_ruido,
            carpeta_imagenes=carpeta_imagenes
        )
        pos_tejido = (tejido_x, tejido_y)
        pos_ruido = (ruido_x, ruido_y)
        return tejido_x, tejido_y, ruido_x, ruido_y, radio_tejido, radio_ruido