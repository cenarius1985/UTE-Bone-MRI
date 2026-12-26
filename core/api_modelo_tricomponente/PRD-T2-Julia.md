# Análisis T2* en Julia

El módulo Análisis T2* procesa las curvas de las ROI y comparte motor con el recálculo y el banco sintético. Se excluyen mapas por píxel, registro, reconstrucción, simulación de adquisiciones y segmentación.

## Etapas y criterios

1. Congelar la imagen SciPy actual. Medir la misma tabla en ambas versiones. Preservar TE en microsegundos, unidades de señal, corrección TR y catálogo de priors.
2. Implementar en Julia Float64 la media y logverosimilitud Rician y chi no central, mono LS y MLE, bi y tricomponente con desplazamiento químico, ancla de médula, bandas, poda y refinamiento. Verificar señales y costes contra las fórmulas originales.
3. Resolver con evolución diferencial reproducible, pulido acotado y multiencuadre mono. Evaluar incertidumbre mediante covarianza, Hessiana y bootstrap de residuos. Conservar la detección de topes y los indicadores de fiabilidad. Reportar discrepancias de modelo, especialmente en mínimos no identificables.
4. Integrar por proceso persistente y serializado, sin red. Mantener en Python la validación de plantilla, selección de priors, lectura y persistencia, contratos de respuesta, trazas y presentación. Si Julia falla, comunicar el error. No cambiar de estimador en silencio.
5. Ejecutar casos de regresión, análisis de señales reales y sintéticas, contrastar rendimiento en frío y caliente, validar API y desplegar solo tricomponent-api con imagen de reversión. El objetivo de comparación es concordancia de señal, parámetros identificables y decisiones de modelo. Los tiempos excluyen lectura y generación de figuras.

## Ampliación al banco de simulación T2*

6. Migrar la síntesis cortical y medular, ruido por canal, fondo de 200 000 píxeles, SNR, sorteo y los 12 escenarios. Mantener el catálogo y las columnas en el adaptador Python. Identificar Julia y Xoshiro en la verdad de cada caso. Las semillas se reproducen dentro de la versión del generador. Para repetir un caso histórico usar su tabla guardada.
7. Enviar cada escenario generado al mismo análisis de producción. Comprobar la comparación con la verdad, las advertencias patológicas, Monte Carlo, la persistencia sintética y la API pública. KomaMRI ya se ejecuta en Julia y queda sin cambios.

## Validación inicial antes de la auditoría del historial

La prueba real usa una adquisición UTE con 12 ecos y 37 reconstrucciones. Se procesaron los rangos 1–12 de uniforme, ponderada y Fisher con ancla fija, además de M2 con ancla fija y medida. Las máscaras son comunes, con 240 píxeles corticales y 65 medulares. Para esta comparación se tomó como fondo la esquina inicial de 20 × 20 y se multiplicó toda la serie por un solo factor hasta un máximo de 50 000. El protocolo compara motores de ajuste. No estima la exactitud clínica ni sirve para seleccionar un método de reconstrucción por sí solo.

| Indicador | Resultado |
|---|---|
| Mediana SciPy / Julia en CPU | 2 090 ms / 53,1 ms |
| Primer ajuste sin precalentamiento de Julia | 19,76 s |
| Modelo recomendado, poda y fiabilidad final | 38 coincidencias de 38 en cada campo |
| Fiables según el resultado final | 7 de 38 en ambos motores |
| Máximo cambio absoluto T2* mono LS / MLE | 0,00133 µs / 7,89 µs |
| Máximo cambio absoluto de RMSE tri LS / MLE | 0,000054 / 0,000226 en unidades de señal |

La mediana usa el último ajuste por caso, un pase de SciPy y dos de Julia. Incluye la llamada a ajustar_tabla y excluye la lectura, figuras y guardado. La API precalienta modelos antes de aceptar tráfico. Algunas variantes compilan en la primera llamada. El motor persistente usa un hilo y serializa las solicitudes por proceso. La GPU no interviene en estas mediciones.

Al comparar resultados intermedios, cambió una bandera de fiabilidad mono y cuatro tricomponente MLE. Hay mínimos distintos en el bi y parámetros poco identificables en el tri. En uniforme de rango 2 el RMSE bi pasó de 790,77 a 460,46. En Fisher de rango 8 el T2* ligado tri LS pasó de 1 500 a 173,21 µs. Una predicción similar no garantiza concordancia de todos los tiempos. Revisar los topes, las amplitudes y la poda antes de interpretar componentes individuales.

## Ensayo sintético por HTTP

Se enviaron los 12 escenarios con semilla 0 a simular y ejecutar. Los siete patológicos devolvieron fiabilidad falsa. En S1 se realizaron dos series de 30 repeticiones con semillas 0 a 29. Los tiempos de referencia BW, PW y BM fueron 280, 6 000 y 60 000 µs.

| Ancla | Mediana BW | Mediana PW | Mediana BM | Con algún tope |
|---|---:|---:|---:|---:|
| Fija a 50 000 µs | 283,30 | 6 064,46 | Excluida por ser fija | 0/30 |
| ROI medular | 281,71 | 6 034,01 | 61 235,15 | 8/30 |

Las 60 repeticiones terminaron. El sesgo mediano de BM fue +2,06 % y la desviación estándar relativa a la verdad fue 29,98 %. El sesgo pequeño no elimina la variabilidad. Para reproducir el ruido se usó Julia 1.11.9, Xoshiro v1 y semillas independientes para señal, fondo (+1) y médula (+1000).

## Operación

- Desde la raíz ejecutar `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build --no-deps tricomponent-api`. El entorno del proyecto Julia está en `julia/Manifest.toml`. El cliente usa `T2_WARMUP=1` y un plazo por llamada de `T2_TIMEOUT_SECONDS=180`.
- Comprobar `GET /api/tricomponent/api/v1/health`, `POST /test/simular` y `POST /test/ejecutar` bajo el mismo prefijo de API. La verdad incorpora el generador. Los resultados llevan motor_ajuste. Se mantienen en Python la preparación de la tabla, la corrección TR, las estimaciones iniciales, los límites según tejido, el control de los barridos y la presentación.
- Ejecutar `python -m pytest tests-code -q` con pytest instalado y Parse configurado para las pruebas de persistencia. Para repetir la medición montar resultados y máscaras e invocar `python tests-code/benchmark_t2.py DIRECTORIO_FECHA DIRECTORIO_MASCARAS REPETICIONES` con el mismo script en las dos imágenes, PYTHONPATH=/app:/app/src. El patrón de carpetas del lote se fija en el script. Usar `python tests-code/compare_t2.py scipy.log julia.log` para regenerar el CSV.
- Imagen local anterior de reversión `diia-tricomponent:before-julia-t2`. Para revertir, etiquetarla con el nombre de imagen de tricomponent-api, recrear solo ese servicio con --no-build --force-recreate y recargar nginx.

## Cierre de pruebas

Imagen desplegada y saludable. La suite completa en Docker con Parse terminó con 555 pruebas aprobadas, 0 fallos y 263 advertencias en 139,96 s. Tras el despliegue se comprobaron salud y los 12 pares de solicitudes simular y ejecutar a través de nginx en el puerto 5770. En la primera pasada los casos S2 mono puro y S4 de bajo SNR también devolvieron fiabilidad falsa para el ajuste tricomponente. La comprobación de transporte no implica que todo escenario deba recuperar tres componentes.


## Auditoría posterior y versión desplegada

La comparación definitiva de la versión corregida está en comparacion-t2.csv. En Julia se ordenan las dos aguas incluso al fijar la médula en bandas libres. Se mantiene local el vector temporal de la Hessiana y del bootstrap para evitar que sustituya los parámetros óptimos en la respuesta. Si falla el refinamiento local se intenta otra escala de diferencias finitas, sin aceptar un resultado peor o sin convergencia. La identificación de motor, estimador y desviación del prior se conserva en el historial y en el recálculo.

### Comparación histórica en modo de lectura

- De 1 212 originales corticales con curva se excluyeron 228 RSS sin media de fondo. Se tomaron el último comparable por sujeto y, como ampliación, los últimos por algoritmo, origen, fiabilidad anterior positiva y médula medida sin congelar. Se eliminaron duplicados. No se sobrescribió el historial. El script tests-code/auditar_historial.py usa GET y recalcular_analisis en memoria. Las series de TE, señal cortical, médula y desviación de fondo se verificaron punto por punto. El CSV privado queda fuera del repositorio.
- Entre 35 sujetos, el último análisis conservó modelo y fiabilidad en 35/35, con 7 fiables. La selección ampliada comprende 79 análisis, de los cuales 58 son CS, 20 SENSE y uno RSS. Son mediciones repetidas y la selección ampliada favorece los casos previamente fiables. No usar esas proporciones como prevalencia.
- En la selección ampliada pasaron de 23 a 15 fiables. Hubo siete podas de BW y un límite de BM entre los ocho que cambiaron. El motor SciPy inmediatamente anterior a Julia reprodujo el rechazo de esos ocho y coincidió con la clasificación Julia en 16/16 controles seleccionados. La versión exacta con que se generaron los originales no está registrada. La diferencia frente al historial no puede atribuirse solo al lenguaje.
- En los 15 fiables en ambas versiones, las medianas de diferencias absolutas fueron 20,07 µs en BW y 228,75 µs en PW. En 13 el valor medular estaba congelado en el recálculo. Los dos ajustes con BM libre cambiaron −0,465 y −4,543 ms. El R² varió como máximo 0,000110 en los 15. No hubo inversión de aguas en ningún ajuste sin poda. Ninguno de los 79 reunió las condiciones de MAP con sus parámetros originales.

### Comparación M2 y simulador

La mediana del último pase en CPU fue 46,42 ms en Julia y 2 090 ms en SciPy. Modelo y poda coincidieron en 38/38. La fiabilidad coincidió en 37/38. En 31 casos hubo poda, 24 BM y 7 BW. En ponderada de rango 3 el refinamiento no confirmó convergencia después de corregir el vector devuelto, aunque el cambio absoluto en RMSE fue menor de 0,000006. Se informa como no fiable, lo que deja 6/38 en Julia frente a los 7/38 iniciales. No se alteró el criterio para aumentar el conteo. M2 mostró una subida inicial de 12 107 a 12 578 entre 30 y 100 µs. La referencia tiene dos ajustes en el lote. Ninguno permite interpretar tres tiempos independientes. Los rangos 12 tienen el menor error de curva frente a M2 en las tres familias. La máscara común procede de la segmentación CS. La equivalencia anatómica entre reconstrucciones no se validó de forma independiente.

El control sigma_prior_bm_relativa en el panel de priors vale cero por defecto. 0,10 aplica un prior gaussiano con desviación del 10 % de la medición independiente en el refinamiento cortical. Se exige ROI bi-componente aceptada, bandas contiguas, ausencia de recorte, de congelación y de poda. Se conservan la ventana dura y los controles del LS. Los resultados indican MAP cuando se aplica. La verosimilitud de datos sigue separada del término de regularización.

En S1, semillas 0–29 y 30–99, la desviación estándar muestral dividida por 60 ms pasó de 29,98 % a 4,62 % y de 31,11 % a 5,43 %. Los dos métodos tuvieron 79/100 fiables. En semillas 100–129, con señal cortical de 60 ms y médula de 48 o 72 ms, la mediana MAP fue 49,55 o 71,39 ms. El prior introduce sesgo si las ROI no comparten la misma constante. No se demostró una mejora en sujetos. Los modos ventana, sin_prior y congelada de diagnostico-simulador.csv corresponden al MAP solicitado, MLE y ancla medida fija. La columna estimador identifica el método aplicado. Los tiempos simulados están en µs. En diagnostico-m2.csv el modo ampliada explora un suelo de 10 ms y no modifica el protocolo original.

Para reproducir los ensayos usar tests-code/diagnostico_t2.py DIRECTORIO_FECHA DIRECTORIO_MASCARAS SALIDA.csv y la variante stress SALIDA.csv. El gráfico se regenera con tests-code/grafico_diagnostico.py a partir de los CSV consolidados.
