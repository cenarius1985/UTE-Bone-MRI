# PRD · Selección persistente, alineación y repeticiones

## 1. Biblioteca manual
- Guardar círculos y polígonos de cortical, médula y ruido como entradas independientes con número estable, etiqueta y sitio anatómico. Persistir en el volumen de análisis.
- Aislar por estudio (fecha y carpeta del sujeto), espacio crudo/alineado y dimensiones. Elegir ámbito de una reconstrucción o todas las compatibles del estudio. Compartir entre carpetas únicamente al elegir el alcance compartido y coincidir el identificador Paciente o la misma adquisición TIBIA. Para nombres ambiguos, limitar al estudio.
- Permitir guardar, seleccionar una o varias, actualizar una etiqueta o el contorno con revisión, borrar una manual y dibujar su reemplazo. Guardar al confirmar y repetir desde los resultados con una copia de las coordenadas. Mostrar únicamente las seleccionadas sobre el eco real. Conservar el flujo clásico.
- En un lote generar un ajuste por cortical y reconstrucción. Para varias ROI de referencia usar la unión de píxeles de cada clase, sin duplicados. Test de aislamiento, persistencia, selección, borrado y unión.

## 2. Regiones automáticas
- Usar las máscaras y el reloj de Mapas T2, conservar S0–S7 como identificadores inmutables. Superponerlas sobre la anatomía real y permitir subconjuntos, sin controles de borrado. Comprobar sectores contiguos y separados.
- La médula ancla el ajuste conjunto. El ruido se mide en el fondo. Mantener separados el dibujo manual y la geometría automática.

## 3. Alineación
- Solicitar al finalizar cada reconstrucción con serie de ecos. Verificar PNG, magnitudes, fase y métricas entre servicios. Serializar escrituras, reutilizar resultados completos y reparar ante pérdida de archivos o fallos. Probar concurrencia, reuso y retirada de un eco en una copia.

## 4. Repeticiones
- Exponer el número de ejecuciones y semilla. Conservar el resultado base. En el motor complejo variar inicializaciones con las mismas observaciones, conservar resultados individuales y mediana, cuartiles y convergencia por ROI. En mapas variar el T2* inicial manteniendo los datos y la primera solución. Conservar por separado los resultados fiables por píxel.
- Verificar una y diez ejecuciones, repetibilidad de la semilla, contadores y exclusión de fallos. No interpretar repeticiones como sujetos independientes.

## 5. Integración
- Comprobar API, interfaz, compatibilidad con flujos anteriores y ejemplos reales en directorios temporales. Documentar resultados y límites.

## 6. Mapas T2 y segmentación

- Reutilizar el anillo completo y el polígono de búsqueda entre módulos que operen sobre el mismo espacio. En grosor conservar rectángulo, cruz o tramo y la rotación cuando corresponda. Cada operación de máscara o grosor trabaja con una geometría activa.
- Conservar la selección reciente en el navegador y los dibujos en SQLite. En perpendicular tiene prioridad la última medición de la máscara. Seleccionar otro rectángulo requiere revisar la semilla y los límites.
- Separar los espacios por dimensiones, alineación, tipo de análisis y propósito. En DICOM incluir archivo, eje e índice de corte. Comprobar recuperación tras recrear el contenedor, aislamiento, revisiones y carga de imagen lenta.
