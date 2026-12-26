# Validación de Julia en el proyecto MRI

**Actualización** · [Graph Cuts multirresolución y control de incertidumbre](graph-multires.md). Este informe anterior describe el prototipo de una sola escala.

25 de diciembre de 2026 · Docker GPU · NVIDIA GeForce RTX 4060

## Decisión de despliegue

Se actualizaron mapas-t2-api, tricomponent-api y frontend. hmrGC conserva la salida de producción. En Mapas T2, después de una separación completada, la sección de validación permite elegir Julia CPU o CUDA y la penalización espacial. La llamada de comparación trabaja en memoria. No cambia los mapas de la sesión, Parse, los Excel históricos ni las bases del estudio.

| Etapa del PRD | Resultado |
|---|---|
| 1 | Referencia de 22 separaciones, 8.030 píxeles. La nueva ejecución de hmrGC reprodujo los cinco campos almacenados. El benchmark mide cálculo y comunicación con el worker. No es una medición integral de lectura y escritura. |
| 2 y 3 | Dixon multieco de seis picos con proyección variable, búsqueda discreta y expansión alfa por cortes de grafo en CPU. CUDA evalúa en lotes las hipótesis de B₀ y R2*. Implementación independiente del algoritmo multirresolución de hmrGC. |
| 4 | CPU y CUDA iguales para las cinco matrices en los 22 casos. Falló la equivalencia contra hmrGC. Se bloqueó la sustitución automática. |
| 5 y 6 | Banco tricomponente de múltiples ROI, Monte Carlo y bootstrap residual. GPU para señal, ruido RSS y clasificación de inicios. El optimizador restringido, el cálculo de incertidumbre y los modelos de ruido siguen en Julia CPU. |
| 7 | Se reutilizó el selector KomaMRI y PyPulseq. KomaMRI pasó 18 pruebas, incluido Nx500 a 12.200 µs. La lectura del ángulo de giro sigue mostrando una diferencia de convención RF. No se validó en escáner. |
| 8 | Histogramas comunes, percentiles por mapa, umbral SNR y residuos por píxel en Julia. Control de paridad con NumPy sobre 22 sesiones. La lectura, los informes, las reducciones por eco y la escritura de Excel continúan en Python. |
| 9 | MRIProcessing comparte estadísticas, alineación y remuestreo desde un montaje de lectura. Se conservan copias locales para ejecución fuera de Compose. Los demás motores conservan sus propios proyectos Julia. |
| 10 | Workers persistentes, carga diferida de CUDA tricomponente, memoria blanda del 20 % y lotes acotados. Dos peticiones simultáneas de comparación correctas usando el worker disponible. No se implementó un planificador global de VRAM, sysimage ni una nueva caché de operadores NFFT. |

## Comparación con los mapas recuperados

Se leyó el conjunto vigente de RESULTADOS-MAPAS-T2 en modo de solo lectura. Se verificaron las listas de TE, incluidos los repetidos. Se tomó el mismo soporte cortical y medular. Tiempos en milisegundos, primera invocación separada de la mediana de las 21 restantes. El primer uso CPU de Dixon en el contenedor con GPU incluye inicialización del worker y el primer uso de CUDA comparte ese proceso.

| Motor | Primera llamada | Mediana posterior |
|---|---:|---:|
| hmrGC | 21.652 | 214,90 |
| Julia CPU | 8.857 | 24,41 |
| Julia CUDA | 16.762 | 35,64 |

El error absoluto medio por sujeto se resume mediante la mediana. T2* se obtiene de 1000/R2* en ms para pares positivos y el PI del modelo de agua de 100 exp(−R2* ΔTE). No se trata de un reajuste de todos los mapas T2* ni del PI total de la señal adquirida.

| Región | Error T2* | Error PI de agua | Diferencia angular media absoluta de agua |
|---|---:|---:|---:|
| Cortical | 3,564 ms | 6,519 pp | 0,439 rad |
| Médula | 0,711 ms | 0,933 pp | 0,023 rad |

En la máscara conjunta los errores medianos de B₀, R2* y PDFF fueron 28,93 Hz, 11,12 s⁻¹ y 42,66 puntos porcentuales. Deben estudiarse la selección del mínimo de campo, los intercambios de agua y grasa y los valores con cancelación de amplitudes antes de usar Dixon para resultados. Los núcleos CUDA y CPU coincidieron exactamente después del almacenamiento en float32 y complex64.

El análisis exploratorio compara por sujeto la mediana de PI del agua cortical con la mediana de Ct.Po de las mediciones US-BDAT enlazadas en la última corrida. No hay registro anatómico punto a punto. Spearman fue 0,169 con hmrGC y 0,210 con Dixon para 22 sujetos. Restringiendo a los 21 con TE largo de 12.200 µs, fue 0,159 y 0,231. El otro sujeto llega a 8.000 µs. Estas cifras no demuestran una mejora y no son directamente comparables con el PI total ni con el análisis de ROI previo.

## Tricomponente

Se enviaron a la API desplegada dos curvas por sujeto de magnitud media de la cortical y la médula. Cada curva se dividió por una sola constante, su máximo, sin modificar la relación entre ecos. Se fijó σ a 0,01 en esa escala, un canal y 82 Hz. Se usaron 4.096 candidatos, tres inicios y semilla 42. Ambas variantes convergieron en 44 de 44 curvas. La diferencia máxima entre motores fue cero en tiempos y fracciones. La mediana después del primer sujeto fue 56,69 ms CPU y 55,48 ms CUDA por par de curvas. El primer par tardó 5,77 s y 120,39 s. No se determinó fiabilidad clínica ni equivalencia al optimizador global original.

El banco sintético de ocho curvas dio una diferencia máxima de 0,0000921 en el vector de parámetros para Monte Carlo y cero para bootstrap. En caliente Monte Carlo tardó 76,51 ms en CPU y 79,82 ms en CUDA. La ventaja de GPU depende del tamaño del lote.

## Uso y repetición

- POST `/api/mapas-t2/api/v1/wf-separation/{wf_id}/compare` recibe `engine` con `julia_cpu` o `julia_cuda` y `regularization` de 0 a 1. El valor probado es 0,01.
- POST `/api/tricomponent/api/v1/test/tri-lote` acepta `mode` con `roi`, `monte_carlo` o `bootstrap` y `backend` con `cpu` o `cuda`. El ejemplo completo está en [bench_batch.py](../../scripts/bench_batch.py). Las fracciones usan unidades de 0 a 1 y la segunda fracción es condicional sobre la porción restante.
- [Validar desde PowerShell](../../scripts/validar_julia_integral.ps1) requiere Docker GPU y la SQLite hermana en su ubicación actual. Envía los resultados de la nueva corrida a una carpeta temporal. Los pasos se probaron individualmente.
- La configuración `T2_BATCH_CUDA=0` desactiva CUDA para el banco. El cálculo convencional y el simulador de producción conservan los motores anteriores. La comparación de mapas solo se ejecuta bajo demanda.
- Datos de prueba en referencia (`wf_base.jsonl`), Dixon (`wf_julia.jsonl`), curvas reales (`roi_julia.jsonl`) y secuencias (`ute-integral.log`).


## Pruebas y estado del despliegue

| Prueba | Resultado |
|---|---|
| Suite de Mapas T2 en Docker | 409 pasaron y 3 omitidas, 63 advertencias |
| Banco, simulador y análisis por lotes tricomponente | 147 pasaron, 71 advertencias |
| Julia local, cortes frente a enumeración exhaustiva, fase, escala y estadísticas | 121 pasaron |
| KomaMRI con Nx500 | 18 pasaron |
| Frontend | TypeScript y compilación Docker correctos |
| API desplegada | HTTP 200 por Nginx para ambas rutas en CPU y CUDA |

Dos diagnósticos buscan carpetas históricas que no existen en el contenedor. La tercera omisión prueba la falta de hmrGC cuando está instalado. Los nueve controles de identidad inicialmente afectados por el montaje pasaron en la corrida completa. Ninguna de las pruebas anteriores se eliminó. El arranque dejó los servicios de cálculo saludables. Docker no encontró las tres imágenes anteriores por su identificador para etiquetarlas como copias de reversión. Se conservaron los motores anteriores en el código.

Los archivos JSONL y los registros de ejecución se conservan localmente para proteger los datos del estudio.
