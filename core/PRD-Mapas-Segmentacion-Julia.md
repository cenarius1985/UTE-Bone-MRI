# Mapas T2* y segmentación en Julia

1. Congelar las dos imágenes de referencia. Conservar los modelos mono Rician y mono con grasa, los tres objetivos y los ocho optimizadores de segmentación.
2. Reemplazar el bucle de SciPy por lotes de píxeles válidos en Julia. Preservar el orden de los ecos, corrección TR, unidades, máscara, muestreo, covarianza y valores NaN. Compartir la misma vía con las series separadas y el análisis de píxeles. Persistir fiabilidad y motor.
3. Ejecutar la búsqueda de umbrales sobre histogramas acumulados en Julia. Mantener geometría, normalización por percentiles de la ROI, modo TEST, etiquetas y formatos. Conservar las convenciones de intervalos de cada objetivo.
4. Validar con imágenes sintéticas, máscaras asimétricas y adquisición real. Comprobar las rutas públicas, archivos, medidas y compatibilidad de los consumidores antes de sustituir las dos imágenes. Conservar las versiones previas para reversión.

## Implementación y límites

Cada API mantiene un proceso Julia 1.11.9 con intercambio binario Float64. Docker usa JULIA_NUM_THREADS=4, JULIA_WARMUP=1 y un plazo por llamada JULIA_JOB_TIMEOUT de 600 s por defecto. El cálculo es CPU. Si falla Julia se comunica el error. FastAPI conserva los contratos, las rutas, Parse y la lectura y escritura de imágenes.

- Mapas. Ajuste Rician por lotes con jacobiano analítico y límites. TE y T2* en µs, corrección TR en Python y escala compartida entre ecos. Se puede elegir mono o mono-fat para señal total. Agua y grasa ya separadas usan mono. Julia también calcula PI y sintetiza las series complejas de seis picos. El solver hmrGC permanece en Python. Se guarda fiable_map.npy y se exponen fiable_url, motor_ajuste y fat_fraction_url cuando corresponde.
- Segmentación. Julia sustituye Mealpy para TSO, HBA, BES, GWO, HHO, CSA, WOA y SCSO con Otsu, Kapur y Tsallis. La semilla editable vale 42 por defecto. También calcula niveles, cavidades, rayos de grosor y tangentes. El trazado inicial, la edición manual, la interpolación y la presentación siguen usando Python y sus bibliotecas.

## Validación local del 25 de diciembre de 2026

Una serie M2 de 12 ecos con máscara previa de otra fecha. Prueba de regresión informática con salidas aisladas y sin escritura en Parse. La correspondencia anatómica de la máscara queda sin validar. Los datos no permiten inferir exactitud clínica.

| Modelo | Píxeles ajustados | Antes | Julia caliente | Máximo cambio absoluto T2* | Máximo cambio en desviación estimada |
|---|---:|---:|---:|---:|---:|
| mono | 240/240 | 1,435 s | 4,64 ms | 0,021 µs | 37,36 µs |
| mono-fat | 240/240 | 1,580 s | 4,99 ms | 0,106 µs | 65,67 µs |

Tiempo de fit_pixels, última de tres ejecuciones Julia frente a una previa. Primera llamada mono en frío de 4,60 s. Misma clasificación de fiabilidad y R² Float32. Cambió la estimación de covarianza con el nuevo jacobiano. En la API aislada ambos trabajos finalizaron con los 8 y 9 archivos previstos. La ruta sin separación ahora acepta mono-fat.

Segmentación del primer eco de 256 × 256, Otsu con dos umbrales, población 30 y 50 épocas. Mediana del tiempo registrado entre los ocho algoritmos de 2,155 s a 0,285 s con precalentamiento. Una ejecución por método y motor. Los procesos aleatorios difieren de Mealpy aunque la semilla permite repetir Julia.

| Método | Etiquetas distintas | Dice nivel 0 | Dice nivel 1 | Dice nivel 2 |
|---|---:|---:|---:|---:|
| BES, GWO, HHO, SCSO, TSO, WOA | 0 | 1 | 1 | 1 |
| HBA | 64 | 0,9999 | 0,9931 | 0,9916 |
| CSA | 180 | 0,9995 | 0,9800 | 0,9791 |

Se verificaron labels.npy, thresholds.npy, convergence.npy, metrics.json, levels_preview.png, la suma de niveles respecto a roi_mask.npy y la selección y relleno GWO con mask_filled.npy. Son comparaciones contra la versión anterior.

## Reproducción y despliegue

Desde /app de cada imagen con PYTHONPATH=/app:/app/src, montar entradas de solo lectura y desconectar Parse. Para mapas ejecutar `python tests-code/bench_julia.py RUTA_M2 MASCARA_NPY 3`. Para segmentación montar /results y ejecutar `SEGMENTACION_DIR=/tmp/results python tests-code/bench_seg.py FECHA CARPETA`. Las pruebas de contratos de mapas requieren montar también el directorio core con los servicios hermanos.

Segmentación pasó 66 pruebas. Mapas pasó 400, con 3 omitidas, 2 fallos esperados de fiabilidad en ruido y señal plana y 4 fallos preexistentes de igualdad byte a byte con análisis T2 en extraerRoi.py, utils_relajacion.py, patient_service.py y alignment_service.py. Se mantuvieron esas comprobaciones.

Desde la raíz ejecutar `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build --no-deps mapas-t2-api segmentacion-api frontend` y `docker exec nginx-diia nginx -s reload`. Se obtuvo HTTP 200 en health de ambas APIs, opciones de segmentación y las dos páginas de administración a través del puerto 5770. Para revertir localmente usar un override de Compose con las imágenes diia-maps:pre-julia, diia-seg:pre-julia y diia-frontend:pre-seed respectivamente, arrancar con --no-build y recargar nginx.

## Ampliación CUDA.jl y concurrencia

El apartado anterior documenta la versión CPU. La nueva versión incorpora CUDA.jl 6.4.2 con cálculo Float64, sin normalización por eco y sin cambio de algoritmo al fallar el dispositivo. El compose básico arranca en CPU. El override GPU usa CUDA en ambos servicios. MAPAS_JULIA_BACKEND y SEG_JULIA_BACKEND admiten cpu y cuda por separado. El arranque lee la caché de reconstrucción en modo solo lectura y puede descargar artefactos si faltan. CUDA se inicializa con el controlador visible en ejecución. Consultar backend en health y backend_julia en metadata.json de trabajos nuevos.

- Mapas. Un hilo CUDA por píxel ajusta los parámetros mediante ecuaciones normales amortiguadas. La estimación inicial y la covarianza con pseudoinversa siguen en CPU. También se ejecutan en GPU PI y la síntesis de agua y grasa. hmrGC permanece fuera de CUDA.jl.
- Segmentación. CUDA normaliza y acumula el histograma con contadores enteros, clasifica niveles y genera etiquetas. Los percentiles, la búsqueda secuencial con Xoshiro y la geometría permanecen en CPU. Las transferencias de imágenes pequeñas pueden costar más que el cálculo.
- Paralelismo. Las APIs tienen procesos Julia independientes. Cada proceso dispone de cuatro hilos CPU y ejecuta lotes CUDA. MAPAS_JULIA_WORKERS y SEG_JULIA_WORKERS admiten de 1 a 8 procesos por servicio, creados bajo demanda. Se deja uno por servicio para limitar memoria y compilación. Cada trabajador adicional abre otro contexto CUDA. Las dos APIs pueden trabajar simultáneamente con el valor predeterminado.
- Igualdad. Se conservan las comprobaciones SHA-256 originales. Mapas incorporó extraerRoi.py, utils_relajacion.py y patient_service.py del análisis, sus priors y el adaptador de estadísticas Julia. La alineación común procede de mapas para mantener la rama de fase y los controles de cobertura. No se recalcularon los análisis históricos.

### Protocolo de rendimiento

En core, montar la carpeta como /core de solo lectura en un contenedor Julia con CUDA.jl, cuatro hilos, GPU y el entorno de mapas instanciado. Ejecutar en el host `python preparar_bench_cuda.py ../resultados/reconstruccion_radial CONTENEDOR`. En el contenedor ejecutar `cd /core && julia --project=api_mapas_t2/julia bench_cuda.jl`. Usar almacenamiento temporal privado en /tmp para los arrays, sin persistir datos de imagen en el repositorio. El script de Julia exige coincidencia de convergencia, fiabilidad, salidas completas de segmentación y repetibilidad paralela, además de diferencias menores a 0,05 µs y 1e-8 en T2* y R² respectivamente. Son umbrales de regresión numérica.

Nueve series CS de tibia con 12 ecos agrupadas por PatientName normalizado del DAT, porque PatientID era constante. Una serie por grupo. El nombre puede tener alias o errores de registro. M2 se trata por separado y puede corresponder a uno de los mismos sujetos. Cada serie usa módulos alineados de 256 × 256 con factor global 50000/máximo. El ajuste usa el decil superior del primer eco y SNR mayor que tres, 6554 píxeles por serie. No es una máscara cortical ni una evaluación anatómica. La segmentación usa el primer eco completo, percentil 1, dos umbrales, semilla 42, población 30 y 50 épocas por método. Objetivos 1 Otsu, 2 Kapur y 3 Tsallis.

Tiempos de dispatch Julia con datos en memoria, incluyendo transferencias y etapas CPU, mediana de tres ejecuciones tras calentamiento. Se excluyen carga, IPC, persistencia, HTTP y arranque. Los lotes comparan 10 pares mono-fat y GWO/Otsu en un proceso Julia con cuatro hilos mediante tareas concurrentes.

### Controles de regresión

En S06 cuatro píxeles mono-fat con R² menor de 0,13 presentaron discrepancias de desviación estándar superiores a 0,01 µs. El caso extremo tenía T2* idéntico en ambos motores y desviación de unos 9,19 × 10⁹ µs, con diferencia absoluta de 1826,43 µs por sensibilidad de la pseudoinversa. El camino CUDA repite el ajuste en CPU cuando la desviación estimada excede diez veces T2*. Es una decisión de reproducibilidad numérica. Se mantuvo el criterio histórico de fiabilidad mono-fat que puede marcar esos puntos como fiables. El benchmark ahora exige también que la desviación difiera menos de 0,05 µs.

Las pruebas completas de mapas en CPU dieron 404 aprobadas, 3 omitidas y 2 fallos esperados. Pasaron las cuatro comprobaciones antes fallidas de igualdad. Con CUDA se ejecutaron las 66 pruebas de segmentación y cuatro pruebas dirigidas de mapas, incluyendo síntesis de agua y grasa y petición HTTP mono-fat. El archivo verificar_paralelo_cuda.py se ejecutó en cada imagen con PYTHONPATH=/app:/app/src, JULIA_BACKEND=cuda y JULIA_WORKERS=2, pasando mapas o seg como argumento. Seis peticiones en pares por servicio reprodujeron las respuestas secuenciales.

Pruebas independientes en contenedores sin red y salidas temporales con el estudio M2. La API de mapas con la misma máscara anterior produjo 240 ajustes por modelo y medianas de 9137,09 y 9715,00 µs, con 8 y 9 archivos verificados. La API de segmentación reprodujo los conteos y objetivos anteriores para los ocho algoritmos en el primer PNG, incluida la selección y el relleno de GWO. Ambos servicios desplegados devuelven HTTP 200 y backend cuda. No se ha ejecutado la suite completa del servicio de análisis tricomponente ni se ha sustituido su contenedor.

### Resultados finales en RTX 4060

Medianas de tiempos por grupo y modelo en ms. Segmentación incluye 24 combinaciones por grupo. Los CSV bench_cuda_mapas.csv y bench_cuda_segmentacion.csv contienen las medidas y diferencias individuales.

| Grupo | Mono CPU | Mono CUDA | Mono-fat CPU | Mono-fat CUDA | Segmentación CPU | Segmentación CUDA |
|---|---:|---:|---:|---:|---:|---:|
| M2 | 126.57 | 80.48 | 147.11 | 56.31 | 5.04 | 5.58 |
| S01 | 119.45 | 27.71 | 134.34 | 86.21 | 4.63 | 5.43 |
| S02 | 118.70 | 29.50 | 139.64 | 94.56 | 4.63 | 5.42 |
| S03 | 109.82 | 22.40 | 169.17 | 85.64 | 4.66 | 5.37 |
| S04 | 112.92 | 24.39 | 165.30 | 135.70 | 4.61 | 5.30 |
| S05 | 110.28 | 24.38 | 138.21 | 100.95 | 4.70 | 5.33 |
| S06 | 105.08 | 22.18 | 111.15 | 41.21 | 4.98 | 6.15 |
| S07 | 103.18 | 30.91 | 127.35 | 84.53 | 4.75 | 5.50 |
| S08 | 104.95 | 23.17 | 171.04 | 80.87 | 4.99 | 5.55 |
| S09 | 103.95 | 25.60 | 111.53 | 39.90 | 4.49 | 5.92 |
| Mediana CS | 109.82 | 24.39 | 138.21 | 85.64 | 4.72 | 5.51 |

| Diez series, segundos | CPU | CUDA |
|---|---:|---:|
| Secuencial | 1,498 | 0,519 |
| Mapa y segmentación concurrentes | 1,546 | 0,491 |
| Dos series concurrentes | 1,282 | 0,438 |

Las 240 comparaciones de segmentación fueron exactas en la salida completa. En CS hubo 58986 ajustes mono y 58896 mono-fat convergentes en ambos motores, sin diferencias en las máscaras de convergencia y fiabilidad. La máxima diferencia absoluta de T2* fue de 0,001813 µs en mono y 0,014715 µs en mono-fat. La desviación estimada difirió como máximo en 0,006806 µs. La aceleración de mapas depende del modelo. Para segmentar imágenes de este tamaño por separado se recomienda SEG_JULIA_BACKEND=cpu si se prioriza la latencia.

## Validación con segmentaciones propias y control de calidad v2

Se usaron los 13 pares de máscaras del servicio de mapas con reconstrucción CS alineada de 12 ecos y grupos S01–S09 definidos como en el ensayo anterior. Se cotejaron fecha, carpeta, algoritmo, referencia de magnitud a 30 µs, dimensiones, áreas y disyunción. La revisión 1 de validacion_roi_t2.csv es la segmentación más reciente por grupo, independientemente de su resultado. Las demás se incluyen como controles y no se suman al resumen. No se transfirieron máscaras a M2. Esta verificación de correspondencia no reemplaza la revisión anatómica manual.

El código anterior aceptaba todo mono-fat convergente y en mono sólo descartaba los límites de S0 y T2*. La repetición en CPU de covarianzas inestables mejoraba la reproducibilidad, sin corregir la clasificación. Ahora ambos modelos conservan los valores y separan la convergencia de la fiabilidad. Se descartaron para fiabilidad los topes de S0 o T2*, las desviaciones estimadas no finitas o mayores al 50 % del T2*, R² inferior a 0,80, variación nula y SNR inicial menor o igual a 3. El filtro previo de entrada del mapa fue SNR > 5. Los límites técnicos elegidos para esta validación son configurables en T2_QC_MAX_REL_STD, T2_QC_MIN_R2 y T2_QC_MIN_SNR. No constituyen umbrales clínicos validados. La desviación procede de la covarianza local del ajuste. En los trabajos nuevos metadata.json contiene control_calidad con los umbrales y el conteo de motivos no excluyentes. Se conserva fiable_map.npy y los mapas históricos quedan sin modificar.

| Región y modelo | Píxeles | Convergentes y fiables antes | Fiables v2 | Desviación > 50 % |
|---|---:|---:|---:|---:|
| Cortical mono | 2391 | 2391 | 2215 | 161 |
| Cortical mono-fat | 2391 | 2390 | 2141 | 249 |
| Médula mono | 774 | 774 | 758 | 15 |
| Médula mono-fat | 774 | 773 | 754 | 19 |

En 52 combinaciones de máscara, tejido y modelo se verificó que las medianas Float32 de T2* coincidieran entre motores. La diferencia máxima individual fue de 0,001953125 µs. Las máscaras de convergencia, fiabilidad y motivos de rechazo coincidieron exactamente. Los mapas numéricos CPU se compararon también con la versión previa, con igualdad exacta. Los cuatro píxeles con incertidumbre extrema del ensayo de S06 procedían de una reconstrucción sin máscara propia en este conjunto. El control independiente de esos índices pasó de cuatro aceptados a cero, sin atribuirlos a un tejido.

La mediana por grupo del tiempo de fit_pixels con ambas regiones juntas fue de 6,59 ms CPU y 8,36 ms CUDA para mono, y 9,14 ms CPU y 12,86 ms CUDA para mono-fat. Cada tiempo del CSV corresponde a cinco repeticiones calientes y se repite en ambas filas del mismo par. Son medidas orientativas de lotes pequeños, no tiempos de API.

Se ejecutaron 408 pruebas CPU con 3 omitidas y 24 pruebas dirigidas CUDA, sin fallos. Para reproducir la comparación se necesita la imagen diia-maps:pre-qc con el código anterior en /app, el código actual en /repo/core, reconstruccion_radial en /radial, mapas_t2_analysis en /masks, acceso NVIDIA y la caché Julia. Usar montajes de lectura y PYTHONPATH=/repo/core/api_mapas_t2:/repo/core/api_mapas_t2/src. Desde api_mapas_t2 ejecutar python tests-code/validar_roi_cuda.py. Las salidas temporales /tmp/roi.csv y /tmp/plots.json contienen estadísticas y recortes sin nombres.
