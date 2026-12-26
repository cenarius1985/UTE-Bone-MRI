# RawData y alineación multieco en Julia

## Objetivo y alcance
Sustituir la extracción independiente de Siemens VD/VE y el registro por traslación de las APIs de mapas y análisis. Conservar rutas, tipos, bobinas, orden de muestras y ecos, fase compleja y escala global. No cambiar los ajustes T2*, los estudios de origen ni el lector cartesiano multidimensional.

## Etapas y criterios de entrega
1. Congelar imágenes previas y contrastar la lectura contra twixtools. Probar datos incompletos, formas e identificadores de canal. No publicar un NPY parcial.
2. Adaptar el lector VD/VE de reconstrucción. Lectura y análisis de cabeceras CPU, extracción paralela de muestras con Julia o CUDA.jl. El contrato es complex64 en orden muestra, canal, adquisición.
3. Migrar ECC de traslación, el método usado por ambas APIs. Remuestrear con cúbica y borde cero. La normalización solo interviene al estimar el movimiento. Aplicar la misma matriz a real, imaginaria y módulo original.
4. Comparar Python, Julia CPU y CUDA con series reales de varios sujetos y máscaras de la misma adquisición. Comprobar igualdad compleja de RawData, error angular circular sobre señal y variación de curvas y T2* por tejido. Distinguir los efectos del remuestreo de las diferencias entre motores.
5. Verificar contratos y regresiones antes de activar. Medir tiempos calientes con transferencias y escritura de RawData. Mantener rollback por servicio y documentar métodos auxiliares y casos no cubiertos.

## Entrega y límites

El servicio de extracción usa un trabajador Julia persistente. Inspecciona la última medición RAID VD/VE, comprueba DMA, dimensiones, canales por lectura y ACQEND, omite sincronización y empaqueta las muestras sin alterar sus bits. CPU usa copias por bloques con hilos. CUDA copia los bloques al dispositivo y reúne muestras por offset. Las cabeceras, el control de finitud y la escritura son CPU. La publicación por archivo es atómica. Se conservan el sufijo _kspace_data_Python.npy, el orden Fortran y la forma. El detalle del trabajo incorpora backend e identificadores de canal. Un lote sin archivos válidos falla. Si hay archivos válidos e inválidos se conservan los válidos y se informa de los fallidos. Otros formatos requieren elegir twixtools explícitamente.

En mapas y tricomponente el registro de traslaciones ECC usa normalización p1/p99 únicamente para estimar los desplazamientos, gradientes centrados, interpolación bilineal para ECC y cúbica en la aplicación final. Los momentos se acumulan en Float64 por eco con hilos CPU o bloques CUDA y se resuelve el sistema de dos parámetros en CPU. Se reutiliza una evaluación si coincide la celda de interpolación y la máscara. La rama CUDA también remuestrea los planos. La fase se calcula sobre real e imaginaria corregidas por separado. Los mapas T2* consumen la rama independiente de magnitud original remuestreada. Se mantiene el contrato de metrics.json y se añade registro.json con las matrices, el orden de los PNG y el motor. Si hay cobertura incompleta de NPY se mantiene la previsualización, se informa en registro.json y se invalida su reutilización. Los métodos auxiliares ORB, euclídeo, afín y correlación de fase mantienen OpenCV. Las APIs siguen en FastAPI.

## Resultados locales en RTX 4060

Se montaron los datos originales en modo lectura. Los códigos S01–S09 proceden de la agrupación previa por nombre normalizado del encabezado. Son grupos técnicos, sujetos a alias. Se usó la última segmentación de cada grupo con 12 ecos CS. Los sujetos de extracción se eligieron al inicio, centro y final de la lista. La selección se hizo por MID de cada reconstrucción. En S05 había dos archivos fuera de esa serie y uno inspeccionado carecía de ACQEND. En S04 el nombre UTE2DCS confundía el orden de los dos últimos ecos. Ahora se prioriza TE seguido de dígitos y us.

| Mediana de tiempo | Python de referencia | Julia CPU | Julia CUDA |
|---|---:|---:|---:|
| RawData por DAT | 1,3941 s | 0,7067 s | 1,3022 s |
| Registro ECC por serie | 248,77 ms | 56,31 ms | 72,34 ms |
| Registro y remuestreo por serie | 266,79 ms | 101,41 ms | 162,22 ms |

RawData incluye lectura del DAT local, procesamiento, transferencias y escritura de NPY en el contenedor. Se excluyó la copia previa desde Windows. Se realizó una medición por archivo y motor después del calentamiento. Las 36 adquisiciones de S01, S05 y S09 sumaron 963 288 000 valores complejos. Coincidieron bit a bit en forma, tipo y muestras con twixtools. Totales de 60,98 s, 29,30 s y 59,04 s respectivamente.

Alineación incluye la estimación con PNG en memoria y el remuestreo de PNG, módulo, real e imaginaria, con IPC y transferencias. Se excluyen lectura, persistencia, peticiones HTTP, compilación y ajuste T2*. Se tomó la ejecución mediana de tres por serie y motor. Las pruebas compartieron equipo con otras cargas. Se usó OpenCV con el mismo orden TE corregido. Julia CPU y GPU coincidieron exactamente en matrices, módulo y complejo. En las 18 regiones de 9 series, frente a OpenCV, los máximos fueron los siguientes.

| Comparación | Diferencia máxima |
|---|---:|
| Componente de traslación | 0,000398 px |
| Fase circular sobre señal de referencia superior a 1e-5 del pico regional | 5,14 × 10⁻⁷ rad |
| Curva media dividida por el primer eco | 2,12 × 10⁻⁸ |
| T2* mono por píxel | 0,0234375 µs |
| T2* mono-fat por píxel | 0,015625 µs |
| Mediana regional de T2* | 0,0009765625 µs |
| Cambios de convergencia o fiabilidad | 0 |

Se aplicó el mismo ajuste Julia de mapas a cada salida alineada, con escala compartida entre ecos, SNR > 5 y máscaras propias. Estos resultados evalúan la equivalencia de las implementaciones sobre reconstrucciones guardadas. No se generó una reconstrucción nueva desde los DAT ni se demuestra que interpolar preserve exactamente la fase respecto de la imagen sin registrar.

## Reproducción y despliegue

En el contenedor de mapas, con twixtools de la imagen de RawData, montar core en /repo/core, reconstruccion_radial en /radial y mapas_t2_analysis en /masks de solo lectura. Usar PYTHONPATH=/repo/core/api_mapas_t2:/repo/core/api_mapas_t2/src y un directorio /tmp privado. Ejecutar python /repo/core/bench_raw.py y python /repo/core/bench_align.py con GPU visible. Los archivos /tmp/raw.csv y /tmp/align.csv corresponden a validacion_rawdata.csv y validacion_alineacion.csv. check_align_api.py necesita RESULTS_DIR=/tmp/ra en cada imagen con PYTHONPATH=/app:/app/src. Los tests de mapas dieron 409 aprobados y 3 omitidos. Los de RawData en CUDA dieron 16 aprobados.

El compose básico usa Julia CPU. El override GPU habilita CUDA. Para estas series pequeñas Julia CPU dio la menor latencia. Se puede seleccionar RAWDATA_BACKEND=cpu o cuda y ALIGN_BACKEND=cpu o cuda en el entorno del override. Los modos de compatibilidad son RAWDATA_BACKEND=twixtools y ALIGN_BACKEND=opencv. Para aplicar cambios desde la raíz ejecutar docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --no-deps --build rawdata-api mapas-t2-api tricomponent-api y recargar nginx-diia. El primer trabajo puede compilar kernels. Para repetir el registro de una serie ya alineada se requiere force=true. No se reprocesaron ni sobrescribieron estudios existentes. Las imágenes locales de reversión son diia-rawdata:pre-ra, diia-mapas-t2:pre-ra y diia-tricomponent:pre-ra.
