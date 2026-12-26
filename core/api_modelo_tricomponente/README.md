# Análisis de ROI (DIIA) - UTE-MRI para Hueso Cortical

Este proyecto constituye un pipeline integral diseñado para el análisis cuantitativo de imágenes por resonancia magnética con tiempos de eco ultra-cortos (UTE-MRI). Su objetivo principal es la cuantificación precisa de los tiempos de relajación transversal ($T_2^*$) en tejidos con un decaimiento de señal muy rápido, tal como el hueso cortical humano. 

El repositorio abarca el flujo completo: desde la conversión de formatos crudos, la alineación por movimiento intra-adquisición, la separación de componentes de agua y grasa, la delimitación y extracción interactiva de Regiones de Interés (ROIs), hasta el modelado matemático avanzado de la relajación considerando distribuciones de ruido características.

---

## 📂 Estructura del Proyecto y Scripts (`src/`)

El núcleo funcional del proyecto se encuentra encapsulado en el directorio `src/`. El flujo es orquestado de manera central e interactiva para procesar estudios de pacientes.

*   **`main.py`**: El script orquestador o *conductor*. Maneja de principio a fin la experiencia de la terminal interactiva. Coordina la ejecución condicional de la conversión DICOM, la llamada a separación agua/grasa, la alineación espacial, y la extracción interactiva de ROIs, culminando en la invocación de los módulos de análisis estadístico $T_2^*$.
*   **`dicom_converter.py`**: Convierte imágenes crudas DICOM a formato PNG de **16-bits reales** (`uint16`). Este script lee y almacena los metadatos relevantes de los DICOM y realiza un reescalado global cuidadoso evitando la alteración de la profundidad radiométrica crítica para la cuantificación.
*   **`alineacion_imagenes.py`**: Módulo responsable de corregir pequeños desajustes espaciales del paciente a lo largo de las adquisiciones muti-eco de un estudio. Implementa métodos como ECC, Phase Correlation, y features ORB.
*   **`UTE-hmrGC-main/`**: Submódulo que ejecuta el método de separación Agua/Grasa basado en *Hierarchical Multi-Resolution Graph Cuts* (hmrGC).
*   **Extracción y Manejo de ROIs**:
    *   `roi_selector.py`: Interfaz gráfica (basada en Matplotlib/OpenCV) para que el usuario demarque interactivamente las zonas de Tejido, Ruido, y opcionalmente Médula ósea.
    *   `extraerRoi.py`: Extrae las métricas estadísticas (promedio, desviación estándar) de la serie de tiempos de eco dentro de las coordenadas definidas por el selector, guardándolas en un Excel (`.xlsx`) jerárquico.
    *   `roi_utils.py`: Funciones de soporte para validación visual geométrica y auto-ajuste para garantizar que las ROIs residen en el *bounding box* de la matriz de la imagen.
*   **Análisis Físico-Matemático**:
    *   `relajacionTransversalBi.py`: Script principal que instancia las clases optimizadoras (Ajustes de Mínimos Cuadrados y Máxima Verosimilitud) sobre los datos.
    *   `utils_relajacion.py`: Módulo fundacional de funciones matemáticas de costo; contiene la definición subyacente de la media y la función de densidad de probabilidad (PDF) Rician, además de las ecuaciones exponenciales y las implementaciones matemáticas de los métodos iterativos como *Peeling*.
*   **Visualización**:
    *   `visualizacion_relajacion.py` y `visualizarRoi.py`: Encargados de la generación de figuras con métricas de Calidad del Ajuste ($R^2$, RMSE, Pearson) y curvas de decaimiento con barras de error.

---

## 🧮 Fundamentos Físicos y Matemáticos

### 1. El Modelo de Ruido Rician

En la reconstrucción estándar de Imágenes por Resonancia Magnética Clínica, la imagen compleja adquirida desde el espacio-k, donde tanto la parte real ($n_{R}$) como la imaginaria ($n_{I}$) sufren contaminación por ruido gaussiano térmico y electrónico independiente, es convertida y almacenada habitualmente como una imagen de **magnitud** ($M$).

Debido a que $M = \sqrt{(s_{ideal} + n_{R})^2 + n_{I}^2}$, la distribución del ruido lineal gaussiano se distorsiona en una **Distribución de Rice** (Modelo Rician). 

**¿Por qué es crítico esto para el T2* del hueso?** 
A valores bajos de Señal-Ruido (SNR), típicos de los tiempos de eco largos al medir huesos compactos, el ruido Rician introduce un significativo **sesgo positivo**, impidiendo que la señal descienda a cero, levantando artificialmente la 'cola' de decaimiento hacia un valor relacionado fundamentalmente a la desviación estándar del ruido de fondo, aproximado como $M \approx \sigma \cdot \sqrt{\pi/2}$. Si ignoramos el modelo Rician y hacemos un ajuste de mínimos cuadrados con una exponencial pura, el algoritmo predecirá un $T_2^*$ sustancialmente más largo y erróneo al intentar ajustarse a este "piso" de ruido artificialmente inflado.

La función del valor esperado (Media Rician $E[M]$) ajustada en la solución, evitando problemas numéricos a través de funciones de Bessel modificadas de primera clase y escaladas exponencialmente ($I_{0e}, I_{1e}$):

$$E[M] = \sigma \sqrt{\frac{\pi}{2}} \cdot e^{-x} \left( (1 + 2x) I_0(x) + 2x I_1(x) \right)$$

Donde:
*   $x = \frac{\nu^2}{4\sigma^2}$ (argumento base).
*   $\nu$ representa la porción de la señal puramente determinista (el decaimiento exponencial teórico sin ruido).

### 2. Procesos de Decaimiento Transversal (T2 y T2*)

Se contemplan dos asunciones de relajo sobre las métricas:

#### Modelo Mono-exponencial
Utilizado predominantemente en tejidos más simples e hidratados (ej. Músculo, Médula). Asume que todos los protones interactúan en un único ambiente o "pool". 
Ecuación directriz acoplada al estimador Rician:
$$S(TE) = S_{0} \cdot e^{-{TE}/{T_{2}^*}}$$

#### Modelo Bi-exponencial (Para Hueso Cortical)
El hueso cortical sano presenta intrínsecamente dos dominantes "pools" o grupos moleculares de agua observables bajo los límites medibles de decaimiento UTE (por encima de ~20-50 $\mu s$):
1.  **Componente Corto ($T_{2,s}^*$): Agua Ligada** (Bound Water, ~50 - 500 $\mu s$). El agua íntimamente adherida a las fibrillas de colágeno mineralizadas orgánicas de la matriz intercelular. Típicamente el 60-80% fraccional de la señal inicial.
2.  **Componente Largo ($T_{2,l}^*$): Agua en Poros** (Pore Water, ~1 - 10 ms). Agua confinada microscópicamente rellenando los poros macroscópicos de los espacios lacuno-canalicular y canales vasculares transversales/Haverisianos. Típicamente el 20-40% restante.

La señal intrínseca sin ruido $\nu$ describe por un ensamble bi-exponencial:
$$S_{Bi}(TE) = \underbrace{S_{0,s} \cdot e^{-TE/T_{2,s}^*}}_{\text{Protones Colágeno}} \ + \ \underbrace{S_{0,l} \cdot e^{-TE/T_{2,l}^*}}_{\text{Protones Poros}}$$

### 3. Estimación Robusta con Priors Informados

Intentar ajustar matemáticamente un decaimiento Bi-exponencial con 5 parámetros libres ($S_{0,s}, T_{2,s}, S_{0,l}, T_{2,l}$ y la desviación del ruido $\sigma$) simultáneamente sobre curvas con valores difuminados Rician, usualmente resulta en mínimos locales fallidos, algoritmos inestables, matrices de covarianza singulares y degeneración matemática (el algoritmo confunde componentes).

Para resolver estas colinealidades del modelado matemático de los datos observados de la vida real, el proyecto implementa dos defensas algorítmicas:

1.  **Inicialización por "Peeling"** (Clásico, Provencher '76 modificado): En primer lugar, se extrae una regresión lineal logarítmica solo en los Tiempos de Eco de la región final ("la cola" de señal) asumiendo que solo la componente del agua del poro sobrevive. Seguido a esto, esa extrapolación recta larga es *restada* lógicamente hacia arriba identificando los residuos puros del componente corto sobre las cabezas, garantizando un punto de arranque (seed $P_0$) sensato al motor optimizador.
2.  **Priors Anatómicos (Informados):** Se sabe que el agua atrapada en conductos macroscópicos del hueso cortical se parece en propiedades magnéticas al de la médula adyacente subyacente. El sistema solicita al usuario extraer paralelamente el decaimiento Mono-exponencial de la médula ósea y automáticamente lo usa como *Referencia Larga*. Durante el descenso algorítmico, el T2 largo ($T_{2,l}$) libre se castiga y encerra mediante bordes rígidos ("*Bounds*") a un margen tolerante del **$\pm 20\%$** en torno a ese valor inicial previo extraído. Esta heurística clínica enraíza fuertemente el algoritmo de fitting en un punto de convergencia físico y real. 

---

## 🛠️ Procesos de Preparación de Imágenes

### Corrección de Movimientos Inter-adquisición
El código proporciona una suite de Alineación `AlineadorImagenes` orientada al registro preciso pre-procesado usando la primera imagen base, pues incluso sutiles milímetros de discrepancia entre mediciones TE afectan catastróficamente la relación temporal sobre pixeles diminutos del cortical. Las estrategias disponibles son:

*   **ECC (Enhanced Correlation Coefficient):** El método de regresión primario no-linear paramétrico. Trabaja midiendo gradientes intensivos holísticos iterando en refinar alineaciones Euclidianas hasta umbrales sub-píxel numéricamente ($10^{-12}$).
*   **Phase Correlation:** Algoritmo operando puramente sobre el dominio transformado discreto de Fourier a través del shift theorem de matrices espaciales para la aceleración en rotaciones rígidas globales. 
*   **Alineación ORB:** *Oriented FAST and Rotated BRIEF*, un método probabilístico que utiliza descriptores binarios basados fundamentalmente en esquinas y ejes en una táctica RANSAC emparejando homografías afines.

La singularidad de la arquitectura actual estriba en la manipulación estricta flotante sobre la subida/normalización dimensional matemática de predicción (rango $0.0 - 1.0$), calculando la matriz *warp*, para seguidamente re-mapearla retrospectivamente (interpolación bicúbica con mapping *Backward*) y aplicarla matemáticamente manteniendo inmaculada la precisión real entera original estricta **16-bit**.

### Separación Grasa/Agua (hmrGC)
Conscientes del artefacto químico intrínseco de banda estrecha llamado Cambio Químico que oscila e interfiere constructiva/destructivamente de fondo si la magnitud tiene trazas hidrofóbicas, acoplamos un pre-filtro sub-ensamblado del módulo *hmrGC* (Multi-Resolution Graph Cuts de estimación jerárquica).

