# PRD · Preparación y recuperación de B₀ para análisis T2*

**Objetivo.** Tener la alineación y el campo preparados antes del ajuste complejo. Reutilizar los archivos válidos y evitar que una ROI tome señal de otra reconstrucción del mismo sujeto.

## 1. Finalización de la reconstrucción

- Solicitar la alineación de las series multieco. Con al menos ocho archivos complejos, solicitar la preparación de B₀ por fecha, carpeta, algoritmo y campo. El valor predeterminado de `B0_TESLA` es 0,55 T.
- Verificar las imágenes originales y alineadas, las métricas y los datos complejos. Coordinar las escrituras mediante el bloqueo compartido de alineación.
- Exigir al menos ocho TE positivos, reconocibles y únicos para el campo de serie. Un fallo en la preparación queda separado del resultado de la reconstrucción.

## 2. Comprobación desde el panel

Al activar **Corregir B₀**, enviar una solicitud por algoritmo al servicio de análisis. El panel muestra el estado y permite volver a verificar. La URL base a través de Nginx es `/api/tricomponent/api/v1`.

| Operación | Contrato |
| --- | --- |
| `POST /b0/prepare` | Enviar `date`, `folder`, `algorithm` y `tesla`. Conservar el identificador devuelto. |
| `GET /b0/prepare/{job_id}` | Consultar cola, alineación, comprobación, cálculo y resultado. Revisar `reused`, `source`, `echoes`, `pixels` o el error. |

Un identificador de trabajo en memoria puede perderse tras reiniciar. Volver a solicitar la preparación permite comprobar los archivos persistentes. La corrección por píxel requiere seleccionar la serie alineada.

## 3. Correspondencia de los datos

1. Extraer la magnitud de la carpeta seleccionada y emparejar cada eco con su archivo de fase alineada. Medir el ruido sobre la contraparte sin interpolar cuando esté disponible.
2. Comprobar la geometría y la cobertura de cortical y médula. Preferir un campo de separación agua–grasa compatible con esa misma carpeta. Si falta, comprobar el campo de serie y, cuando sea necesario, calcular el campo para las ROI.
3. Identificar la caché por rutas, tiempos de eco, campo, geometría, índices de máscara y señal compleja. Verificar dimensiones, valores finitos y suma de comprobación del mapa de serie. El cálculo de campo usa hmrGC en Julia sobre CPU.
4. Conservar en el historial la reconstrucción, la selección, los parámetros y la fuente del campo. Para repetir un lote, verificar las coordenadas y comparar los valores de extracción por eco.

## 4. Recuperación y límites

Si el almacenamiento se interrumpe, comprobar primero los volúmenes y los servicios. Verificar la alineación y el mapa antes de reintentar los análisis afectados. Conservar los resultados previos para comparar.

**TE duplicados.** El preparador automático rechaza una carpeta con TE repetidos. Identificar los bloques de adquisición mediante MID y metadatos, comprobar la trayectoria y preparar cada serie con TE únicos por separado. La auditoría histórica separó los bloques explícitamente. El selector automático de bloques dentro de una carpeta mixta sigue pendiente.

## 5. Pruebas y aceptación

| Caso | Resultado esperado |
| --- | --- |
| Serie válida y segunda solicitud | Se reutiliza el campo sin volver a ajustar. |
| Mapa ausente o corrupto | Se regenera y se vuelve a verificar. |
| Cambio de reconstrucción, fase o espacio | Se comprueba de nuevo la correspondencia de archivos y máscara. |
| ROI fuera del soporte de serie | Se conserva la selección completa y se intenta el cálculo específico. |
| Reinicio y repetición | Comparar TE, número de píxeles, señal cortical, médula, ruido y T2* de ambas aguas. |

**Validación local del 26 de diciembre de 2026.** Se verificaron 225 reconstrucciones de 22 sujetos y 234 campos. Nueve carpetas contenían dos adquisiciones. Tras reiniciar Docker, las seis ROI de un lote M2 conservaron la extracción y los T2* de ambas aguas con diferencia de 0 µs frente a la ejecución anterior. Solo una ROI cumplió el criterio independiente del agua de poro. La reproducibilidad de esta repetición y la fiabilidad del modelo son evaluaciones distintas.

[Pruebas de preparación](../core/api_modelo_tricomponente/tests-code/modulo_tricomponente/test_series_field.py) · [Pruebas del motor](../core/api_modelo_tricomponente/tests-code/modulo_tricomponente/test_unified.py) · [Índice](PRD.md)
