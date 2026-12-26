# Migración del servicio de reconstrucción

Objetivo. Sustituir TensorFlow MRI en las rutas radial, libre y cartesiana. Mantener FastAPI, extracción Twix, contratos de archivos, plantillas y el algoritmo opcional MRIReco de Koma. No modificar estudios anteriores.

1. Inventario. El servicio app/services/reconstruction.py extrae o reutiliza NPY, llama a coordinador.process_batch y escribe metadata. coordinador_libre comparte los operadores radiales y cartesianos. coordinador_cartesiano añade homodyne, zero fill y el puente HDF5 a Koma. guardar.py y utils.py exportan las señales consumidas por mapas T2 y tricomponente.
2. Motor. Adaptar radial.jl, iterative.jl y solve.jl de Proyecto-Tesis/RESULTADOS-RECO-UTE. Un proceso Julia persistente y serializado por API, GPU CUDA, caché de una geometría verificada. Preservar orden ADC, regularización y escala. Retirar dependencias TF.
3. Configuración. Extender el catálogo dinámico de plantillas y registrar parámetros efectivos, dispositivo, iteraciones, tiempos, TE y factores por eco. Rechazar datos incompletos.
4. Cuantificación. Restaurar la escala de entrada después de resolver. Mantener NPY cuantitativo sin amplificación ni recorte, ventana común por algoritmo en las vistas y ganancia opcional sólo en PNG.
5. Aceptación. Probar GPU real, tres algoritmos y ecos sintéticos proporcionales (error relativo de amplitud < 0,5 %), FFT frente a NumPy, plantillas y lectura HTTP de resultados. Contrastar con datos disponibles. La prueba proporcional no acredita equivalencia clínica. Para revertir, volver a la imagen y código previos manteniendo separados los resultados.

## Contrato y operación

El plano de control sigue en FastAPI. El cliente abre un trabajador Julia por proceso, usa directorios temporales independientes para las matrices y serializa las solicitudes. La primera carga puede descargar los artefactos CUDA y compilar durante varios minutos. Compose conserva la caché en el volumen diia-reco-julia-cache. El tiempo máximo de cada solicitud se configura con RECO_TIMEOUT_SECONDS (1800 de fábrica). La imagen requiere una GPU NVIDIA para las rutas CUDA. El algoritmo cartesiano opcional mrireco usa la API de Koma y su volumen HDF5 independiente.

El lector Julia de Siemens VD/VE preserva el orden ADC y verifica la identidad de las bobinas. En métodos independientes, si no reconoce la estructura, se conserva twixtools como lector alternativo para todo el lote. Las extracciones previas se reutilizan si coinciden la carpeta y los nombres de todos los archivos. Una extracción incompleta falla antes de exportar.

En la raíz del repositorio, ejecutar en un host NVIDIA con Docker y soporte GPU.

```sh
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build --no-deps reconstruction-api frontend
docker exec nginx-diia nginx -s reload
```

El panel lee GET /api/v1/params/defaults y su variante ?tipo=cartesiana. PUT /api/v1/params/profile guarda el perfil radial validado. POST /api/v1/reconstruct admite algorithms y params. GET /api/v1/jobs/{id} indica el estado. GET /api/v1/results/{fecha}/{carpeta} devuelve archivos, parametros_usados y reconstruction. El JSON completo está en GET /api/v1/files/{fecha}/{carpeta}/metadata.

### Decisiones numéricas

- La trayectoria UTE se expresa en ciclos por píxel. Los vectores del ADC se conservan y las matrices de puntos por proyección se transponen antes de aplanar. El plan se reutiliza sólo si coinciden nodos, dimensiones, canales, ponderación y parámetros geométricos.
- El ajuste CS usa TV y ADMM con CG interno. SENSE usa Tikhonov y CG. Ambos dividen por el máximo absoluto de entrada para resolver y lo restituyen antes de exportar. El filtro circular es opcional. El operador Toeplitz se verifica contra NUFFT directa con error relativo inferior al 1 %.
- RSS utiliza la suma cuadrática de los adjuntos por bobina. NFFTTools.sdc incorpora un factor de mínimos cuadrados. Normalizamos los pesos a suma N, con N igual al lado de la matriz. El factor depende de la trayectoria y se registra como rss_density_gain. La espiral libre usa 50 pasos Pipe por defecto y radial RSS usa 10. CS y SENSE usan 50.
- Para cada algoritmo, el máximo de la magnitud de todos los ecos define una única ganancia de 65535/máximo. La magnitud NPY y DICOM se almacena en uint16. La cuantificación de mayor precisión usa numpy/complex en complex64. El PNG admite percentil y ganancia por eco, desactivada por defecto. Los perfiles antiguos con ganancia mayor que uno solo la aplican al PNG.
- La FFT cartesiana es ortonormal y centrada. Los volúmenes grandes se dividen por bobina para no cortar kz. SENSE estima Walsh sobre la imagen en el espacio de cortes. La corrección de perfil es opcional. Los datos de adquisición como TE proceden del nombre Siemens o Phoenix. El usuario puede editar los parámetros de reconstrucción y metadatos del catálogo.

## Evidencia de aceptación

GPU NVIDIA GeForce RTX 4060. Se procesaron 12 ecos Siemens VD/VE de 0,03 a 25 ms, 21 bobinas, 1 574 000 muestras por canal y matriz 256 × 256. La prueba HTTP descargó los 396 archivos de imagen, además del Excel y metadata. Los 36 pares de magnitudes NPY y DICOM coincidieron. La diferencia frente al módulo complejo escalado fue menor que una cuenta en todos los píxeles.

Comparación de magnitudes complejas con la serie histórica de los mismos nombres de adquisición y parámetros comunes. La deriva se calcula como el máximo de |r(TE)/r(TE inicial) − 1| con r igual al cociente de normas L2 Julia / histórico.

| Método | Correlación mínima | Rango de r | Deriva máxima | Media de cálculo por eco caliente |
|---|---:|---:|---:|---:|
| CS | 0,99958 | 1,00004 a 1,00061 | 0,057 % | 2,510 s |
| SENSE | 0,99960 | 0,99895 a 0,99958 | 0,063 % | 0,030 s |
| RSS | 0,99996 | 0,99055 a 0,99213 | 0,159 % | 0,181 s |

Los tiempos excluyen el primer eco, la preparación compartida (media de 1,558 s por eco caliente), lectura, transferencia de archivos y exportación. No se midió aceleración frente a TensorFlow. Se conserva una diferencia de escala absoluta en RSS inferior al 1 % en esta serie. No mezclar ecos de distintos motores, matrices, algoritmos o perfiles en un mismo ajuste.

La prueba sintética con T2* de 6 ms, TE de 1, 5 y 9 ms y amplificación PNG habilitada recuperó 5,99952 a 6,00001 ms en los tres algoritmos. Esta prueba verifica la proporcionalidad y el formato, y la comparación real evalúa una serie. Ninguna establece equivalencia clínica ni descarta sesgo local por ruido o regularización.

### Repetición

Desde el directorio del servicio dentro de una imagen de prueba con GPU, instalar httpx para TestClient. La prueba de API crea carpetas temporales y se ejecuta en un proceso propio. La auditoría HTTP y la comparación histórica son de solo lectura.

```sh
python tests-code/test_parametros_reconstruccion.py
python tests-code/test_cuda_api.py
python tests-code/test_libre.py
python tests-code/test_reconstruccion_cartesiana.py
python tests-code/audit_http.py http://localhost:8000/api/v1 JOB_ID
python tests-code/compare_series.py CARPETA_JULIA CARPETA_HISTORICA
```

Para las comparaciones cartesianas completas se requieren los dos Twix y DICOM indicados en test_reconstruccion_cartesiana.py, además de la conexión a Koma. Sin esas referencias el runner omite las pruebas correspondientes.

## Pruebas cartesianas y no cartesianas

La prueba de correlación cartesiana busca la mejor pareja entre cortes y orientaciones según el criterio histórico del repositorio. El umbral se aplica al mejor método de la serie. No es un porcentaje de exactitud por vóxel.

| Prueba | FFT | SENSE | MRIReco.jl | Umbral histórico |
|---|---:|---:|---:|---:|
| Localizador 2D de 26 cortes | 0,7632 | 0,7158 | 0,7632 | 0,75 |
| MPRAGE 3D con recorte central y suavizado | 0,6156 | 0,6148 | Sin prueba | 0,35 |

En el localizador, SENSE por sí solo queda por debajo de 0,75. El perfil estimado a partir de la misma imagen dio 0,4346 y se dejó como opción profile_correction, apagada de fábrica. En MPRAGE la versión previa usaba particiones de k-space para estimar sensibilidades por corte. La versión migrada calcula Hann y Walsh después de transformar kz. El modo libre se comparó con una DFT directa del fantoma, con correlación de 0,9877 en radial de ángulo dorado y 0,7736 en espiral.

Las plantillas nuevas parten con echo_max_amp igual a 1. El perfil local anterior se preserva y tiene un límite de 8 para el PNG. Para comparar visualmente el decaimiento sin esa ganancia, seleccionar 1 en la plantilla. El límite no interviene en la magnitud cuantitativa.

## Despliegue de validación

La corrida local de validación se identifica como 003405_cuda-full del 25 de diciembre de 2026. El frontend, API de reconstrucción y proxy sirven la misma salida archivada en el volumen local. La API tiene 19 campos para UTE y 5 para cartesiana. Se conservaron imágenes locales de retorno diia-reco:before-julia y diia-frontend:before-julia. Para una reversión local, etiquetarlas con los nombres de servicio previos y recrear solo los dos contenedores con --no-build --no-deps. Recargar nginx tras la recreación. Los estudios no se borran.

El cierre de pruebas registró 5/5 de parámetros, 21/21 en libre y 30/30 en cartesiana. Se ejecutó además el caso libre con Twix real, que en el primer contenedor se había omitido por falta del montaje. La última ejecución cartesiana contó con ambos Twix, ambos DICOM de referencia y el motor de Koma. La regresión CUDA/API incluyó FFT 3D frente a NumPy y SENSE con y sin corrección. Next.js completó el build y TypeScript. La auditoría de 396 archivos se repitió a través de Nginx después de desplegar.


## Ampliación experimental de RESULTADOS-RECO-UTE

1. Selección del operador. La plantilla radial ofrece `params.engine` y la libre ofrece `motor.engine`. Se conserva `cuda` como valor inicial. Con `mrireco`, MRIReco.jl 0.9.2 construye NFFTOp sobre CuVector para la NUFFT y su adjunto. Ambos motores comparten NFFT.jl, densidad, Walsh, CG, TV-ADMM y exportación. Los solvers son los adaptados de la tesis. La ruta cartesiana de Koma sigue independiente.
2. Serie conjunta. Se leen los Twix VD/VE, se seleccionan las bobinas comunes por ID y se ordenan los TE por nombre. No se reutilizan cachés NPY sin IDs en trabajos conjuntos. Una sola trayectoria y un mapa Walsh del primer eco. ECC estima desplazamientos en magnitudes CS. El desplazamiento se aplica al espacio k por rampa de fase. La alineación de fase usa el parche original escalado a la matriz elegida. La normalización del registro se limita a la estimación de movimiento.
3. Selección de métodos. Se conservan cs, sense y rss por defecto. Las nueve alternativas se solicitan por `algorithms`. El rango debe caber en la serie. Para Fisher se requieren los TE en ms 0.03, 0.06, 0.1, 0.2, 0.5, 1, 2.5, 4, 8, 12.2, 20 y 25. Las bases proceden de 12 000 señales y semilla 20261222. Los ajustes posteriores de ROI y RBF pertenecen al análisis de las imágenes.

| Identificador | Base temporal | Operador normal |
|---|---|---|
| control | Identidad, sin traslación | Directo |
| m1 | Identidad | Directo |
| m2 | Identidad | Toeplitz |
| m3 | Uniforme 4 | Directo |
| m4 | Ponderada 4 | Toeplitz |
| w4d | Ponderada 4 | Directo |
| uniform, weighted, fisher | Uniforme, ponderada o Fisher de rango editable | Toeplitz |

Ejemplo para POST /api/v1/reconstruct

```json
{
  "input_path": "serie",
  "job_name": "ute_conjunta",
  "algorithms": ["m2", "m4", "fisher"],
  "params": {
    "engine": "mrireco", "joint_ecc": 1, "joint_phase": 1,
    "subspace_rank": 4, "early_weight": 4, "early_tau_ms": 0.6
  }
}
```

4. Control cuantitativo. `reconstruction.echoes[].info` indica rango, pesos, residuo por mapa, iteraciones totales, tiempo de resolución de la serie y promedio por eco. `projection_error` mide ‖B − UUᴴB‖ / ‖B‖ para el término derecho multieco, antes de CG. No equivale a un error de T2*. Comparar los rangos reducidos con M2 para cada adquisición. La ventana PNG es independiente de la magnitud NPY y DICOM.
5. Verificación. Ejecutar tests-code/test_cuda_api.py con GPU y httpx. El fantoma monoexponencial de 6 ms dio una desviación máxima absoluta de la curva de norma relativa al primer eco menor que 0,000001 a rango completo. A rango 4 fue 0,1535 para M3 y 0,1515 para M4 y W4D. Es una limitación del subespacio para esa señal. Mantener estos métodos experimentales fuera de la selección inicial.

### Validación del motor seleccionable

Se ejecutó una prueba aislada en RTX 4060 con la misma serie VD/VE de 21 bobinas y 12 TE de la referencia 003405_cuda-full. Se solicitaron los doce métodos con el operador MRIReco.jl 0.9.2 NFFTOp en CUDA. La auditoría HTTP verificó 1584 archivos (11 por eco y método), metadatos, Excel, TE y campo magnético. Las magnitudes DICOM y NPY coincidieron píxel por píxel y la diferencia respecto a la magnitud compleja multiplicada por la ganancia común fue inferior a una cuenta. Los tiempos conjuntos excluyen la preparación común y la compilación inicial puede dominar la primera ejecución.

| Comparación | Medida | Resultado |
|---|---|---|
| CS, RSS y SENSE frente a la referencia CUDA | Máxima deriva relativa de la razón de normas respecto al primer eco | 5,04 × 10⁻⁸ o menos |
| M1 frente a M2 | Error relativo de la pila compleja | 0,0000775 |
| W4D frente a M4 | Error relativo de la pila compleja | 0,0000811 |
| Ponderada de rango 4 frente a M4 | Error relativo de la pila compleja | 0 |
| M3, M4 y Fisher de rango 4 frente a M2 | Máxima diferencia absoluta de las curvas de norma normalizadas al primer eco | 0,3332 / 0,3350 / 0,3271 |

Los métodos directos y Toeplitz se comparan con la misma base. La reducción de rango cambia la señal incluso al mantener la misma ganancia entre ecos. Estos resultados corresponden a una sola serie y a un fantoma. La prueba sintética final también verificó la reordenación de bobinas por ID en Twix y los indicadores de proyección.

## Barrido de rango y contrato entre servicios

Se conservan la referencia M2 y 12 carpetas de barrido en resultados/reconstruccion_radial/resultados/2026-12-25, con prefijo `012528_ute_`. Cada carpeta de rango contiene uniform, weighted y fisher. Los 37 resultados salen de una sola preparación de trayectoria, sensibilidad, traslación y fase. Se usaron las imágenes CS de 003405_cuda-full para calcular los desplazamientos. La correlación de magnitud del primer eco con la serie de la máscara previa fue 0,99995. No se cambió el rango inicial de las plantillas.

El análisis de 240 píxeles de la máscara cortical seg_20261211_154952_1b9e62 empleó `fit_pixels` del servicio de mapas, con modelo mono, filtro SNR de M2 mayor de 5, ruido de fondo propio de cada reconstrucción y una sola ganancia calculada desde M2. Se convirtió T2* de µs a ms. No se aplicó compensación de TR. La comparación usa el error absoluto medio entre píxeles pareados y el percentil 95. No es una validación de los componentes cortos del modelo tricomponente.

El informe y CSV están en docs/validacion-ute. Los mapas y tiempos medidos se guardan en resultados/validacion_ute/2026-12-25_012528. En t2star_ms.npz, mask es booleana y las demás claves son m2_12 y cada familia seguida de guion bajo y rango. Fuera de la máscara se guarda NaN.

Para repetir en un directorio nuevo, usar la imagen de reconstrucción con GPU y el directorio de trabajo /workspace. Extraer con src.reconstruccion.extract_twix(..., joint=True), dejando ktraj_data.npz junto a los NPY. La referencia debe ser de la misma serie con los mismos nombres. Ejecutar los dos primeros comandos dentro de esa imagen, el tercero dentro de mapas con /app y /app/src en PYTHONPATH y el último con Python y NumPy. Ajustar los montajes a la ubicación de los datos.

```sh
python tests-code/sweep.py sweep /tmp/raw /baseline /tmp/grid
python tests-code/sweep.py export /tmp/grid /baseline /tmp/exports
python /bench/fit_sweep.py /tmp/grid /path/to/mask_cortical.npy
python tests-code/report_sweep.py /tmp/grid ../../docs/validacion-ute
```

La plantilla del informe contiene la interpretación de esta serie. Actualizarla si se cambia de adquisición. El tiempo es la mediana de cinco ejecuciones sincronizadas con orden aleatorio tras calentamiento. El tiempo de preparación incluye compilación en frío y no se suma a cada resolución.

Los trabajos conjuntos con ECC generan, además de los originales, png/magnitude_alineadas con metrics.json, numpy/complex_alineadas con el módulo cuantitativo, numpy/complex_fase_alineadas con los complejos y numpy/magnitude_alineadas con las cuentas. Los PNG conservan el JSON de espaciado que lee segmentación. El control sin registro y los trabajos sin ECC requieren alineación independiente si el consumidor la exige. Para verificar, copiar tests-code/audit_consumers.py a cada contenedor y ejecutar con el servicio, fecha y prefijo. Se verificaron las 37 series en reconstruction-api, mapas-t2-api, tricomponent-api y segmentacion-api, incluidas las entradas de separación agua/grasa. La auditoría no ejecuta la separación ni el ajuste tricomponente.
