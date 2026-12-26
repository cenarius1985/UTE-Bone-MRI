# Graph Cuts multirresolución y fiabilidad de T2*

25 de diciembre de 2026 · Docker · GeForce RTX 4060

## Qué cambió

En Mapas T2, antes de iniciar una separación, se puede elegir hmrGC, Julia CPU o Julia CUDA. La API recibe `graph_engine` con los valores `hmrgc_python`, `julia_cpu` y `julia_cuda`. El valor predeterminado sigue siendo hmrGC. El Excel registra el motor asociado a cada separación. El comparador trabaja en memoria con un factor de regularización de 1 por defecto.

La implementación es híbrida. hmrGC conserva la pirámide de 5,5 mm, 1,5 mm y resolución nativa, sus restricciones de campo, la búsqueda VARPRO de mínimos, la estimación de R2* y el cálculo final de imágenes. Julia construye el grafo por columnas de mínimos ordenados y cuantifica las capacidades. El motor CPU usa Dinic. El motor CUDA calcula pesos entre columnas y resuelve el flujo mediante empuje y reetiquetado en GPU. El ensamblaje y la certificación del corte se realizan en CPU. Se comprueba que el coste del corte sea igual al flujo al sumidero y se asignan los empates al lado de la fuente. No se copian campos de referencia para alimentar el cálculo.

## Causa de la diferencia cortical

Se procesaron las mismas 22 adquisiciones, máscaras y listas de TE con tres métodos. El error se calcula contra hmrGC multirresolución y se resume con la mediana entre sujetos de la media de los errores absolutos por píxel. El PI de agua en esta comparación se evalúa con el R2* compartido y el intervalo de ecos real.

| Método | Error B₀ cortical | Error PI cortical | Error PI médula | Píxeles corticales con diferencia de campo >40 Hz |
|---|---:|---:|---:|---:|
| Dixon anterior con expansión alfa | 39,03 Hz | 6,519 pp | 0,933 pp | 2.844 de 5.756 |
| hmrGC con una resolución | 0,70 Hz | 0,226 pp | 0,063 pp | 18 de 5.756 |
| Grafo multirresolución Julia CPU y CUDA | 0 Hz | 0 pp | 0 pp | 0 de 5.756 |

El cambio de escala explica parte de la diferencia. La mayor mejora ya aparece al conservar la generación de candidatos, la ponderación de señal y los costes de hmrGC en una sola escala. El método anterior buscaba en una rejilla fija y aplicaba una distancia truncada entre etiquetas. En la médula solo 22 de 2.274 píxeles habían cambiado más de 40 Hz. El umbral de 40 Hz es descriptivo. Esta comparación no permite atribuir a cada componente del método una fracción independiente del error ni identificar por sí sola intercambios agua/grasa.

## Validación y tiempos

Se usó la lista activa de RESULTADOS-MAPAS-T2 en modo lectura. La comparación de cada grafo cubrió 8.030 píxeles y tres escalas por sujeto. Las cinco matrices W, F, B₀, R2* y PDFF coincidieron exactamente con los datos almacenados en ambos motores. Los 66 cortes por motor dieron el mismo flujo entre CPU y GPU. Los ecos repetidos se conservan en la separación y se exporta una sola copia de cada TE sintético.

| Prueba | hmrGC | Julia CPU | Julia CUDA |
|---|---:|---:|---:|
| Separación, mediana tras el primer uso | 139,64 ms | 138,63 ms | 143,78 ms |
| Separación en la prueba con procesos independientes | — | 199,59 ms | 196,17 ms |
| Separación, síntesis y ajuste de agua y grasa con PI | — | 255,99 ms | 383,98 ms |

Cada fila corresponde a una prueba distinta. Se excluye la primera invocación, que incluye compilación. Las dos últimas filas usan dos procesos persistentes y tiempos de cómputo por sujeto sin lectura inicial, archivos ni presentación. La GPU no aporta una mejora estable para estas máscaras pequeñas. Se recomienda Julia CPU si se desea usar el nuevo motor.

Al cambiar únicamente el grafo, la síntesis, el T2* ajustado, la máscara y el PI se reprodujeron exactamente frente a hmrGC recalculado con el mismo backend. Al cambiar también el backend de síntesis y ajuste, las 44 series conservaron exactamente la señal compleja, el PI, las posiciones finitas y las banderas de calidad. El máximo cambio de T2* fue 0,001953125 µs, por debajo de la tolerancia previa del proyecto de 0,05 µs.

La comparación histórica es distinta. El archivo contiene 42 PI separados y faltan dos. La fase histórica se desvió como máximo 2,59 × 10⁻⁷ rad y el PI 0,0000153 pp. Para R2* positivo el máximo cambio de T2* fue 0,046875 µs. Dos píxeles corticales de una adquisición con R2* cero producen cuatro valores de agua y grasa sin tiempo finito de origen. En agua, la diferencia del ajuste histórico llegó a 85.009.432.576 µs. También se reproduce con el motor hmrGC actual. Las versiones históricas usaron otra implementación de síntesis y ajuste. No se considera válida la comparación de un T2* finito con una señal de agua sin decaimiento. Se conserva el número ajustado y se desactiva su marca de fiabilidad con el motivo de R2* de origen. No se cambiaron los archivos históricos.

## Análisis de ROI

La convergencia y los límites por sí solos dejaban pasar estimaciones con incertidumbre excesiva. El nuevo control exige que cada T2* libre del ajuste mono o tricomponente tenga una desviación estándar finita, positiva y como máximo del 50 % del tiempo estimado. El umbral se tomó del control vigente en mapas y se ajusta con `T2_ROI_MAX_REL_STD`. Es un criterio operativo sin validación clínica. Se conservan los controles de límites, convergencia y monotonicidad. Un tiempo fijado a priori no recibe la prueba de incertidumbre. El bicomponente de referencia sin covarianza mantiene su criterio previo. La API distingue el motivo LSQ o MLE y lo incluye en resultados, historial, recálculos e informes.

Se recalcularon en memoria 148 registros corticales de seis sujetos con el segundo TE corregido a 60 µs y los priors originales. Hay repeticiones. El conjunto no representa 148 sujetos ni se debe confundir con las 44 curvas de la prueba de dispositivos. Convergieron 147 registros. El cambio máximo de tiempos respecto a la tabla corregida fue inferior a 5 × 10⁻⁹ µs. De los 22 antes fiables solo uno conservó la marca y los 126 previamente no fiables siguieron así. Los 21 reclasificados presentaron incertidumbre de T2_pw y 16 también de T2_bw. No se actualizaron los documentos históricos de Parse.

En el ensayo separado de dos curvas medias por sujeto, con el mismo modelo tricomponente y límites fijos para ambas regiones, convergieron 44 de 44. Todas tocaron límites, con incertidumbre adicional en 15 corticales y 21 medulares. Esta prueba de equivalencia de dispositivos no sustituye al análisis específico de cada tejido.

## Reproducción

- [Script de comprobación](../../scripts/validar_graph.ps1) con PowerShell 7, Python, Julia y Compose GPU. Los pasos se ejecutaron individualmente. El script guarda nuevos informes en una carpeta temporal.
- Comparación de motores (`multires.jsonl`), prueba de una escala (`graph_ablation.jsonl`), ejecución por dispositivo (`graph_paired.jsonl`), control con ajuste CPU (`parity_cpu.jsonl`), control con ajuste CUDA (`parity_multires.jsonl`).
- Registros corticales (`quality_final.jsonl`) y curvas medias por sujeto (`roi_graph.jsonl`).
- Pruebas de regresión en Docker, 409 de mapas y 540 del tricomponente superadas, con seis omisiones por datos de diagnóstico locales, ausencia simulada de hmrGC o dependencia de Parse. Pruebas Julia, 320 verificaciones de flujo y desempate por enumeración exhaustiva y 9 de fiabilidad. Se verificó el acceso por Nginx al selector y a las dos comparaciones.

Los archivos JSONL y los registros de ejecución se conservan localmente para proteger los datos del estudio.
