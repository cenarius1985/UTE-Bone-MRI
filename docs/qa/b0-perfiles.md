# B₀ de hmrGC y perfiles con pesos reajustados a 0,55 T

## Uso

En Banco T2 o Análisis T2 selecciona el motor complejo, banda libre, seis picos con pesos individuales y corrección por píxel hmrGC. En datos reales, el selector exige el mapa correspondiente a la segmentación, archivos con fase preservada, reconstrucción y ecos. La comparación aquí usa mapas calculados de nuevo para el banco. No se reemplazaron los mapas de usuarios.

El campo local se centra en la mediana de cada ROI. La DE del ancla controla cuánto puede alejarse el campo ajustado de esa referencia. Se usaron 8 Hz como valor experimental configurable. Cero desactiva la penalización absoluta y conserva la corrección relativa por píxel. La DE por píxel de 2 Hz se emplea para cuatro perturbaciones adicionales por ajuste. La dispersión de esos reajustes se combina en cuadratura con la incertidumbre local.

Al marcar **Reajustar los seis pesos**, Julia estima el óptimo conjunto de referencia para los perfiles de las dos aguas y la grasa. Cada punto fija el tiempo elegido y vuelve a optimizar los demás parámetros, incluidas cinco razones logarítmicas respecto al pico dominante. Las seis amplitudes son positivas y suman uno. El ajuste principal conserva los pesos estimados en médula. Los tiempos del óptimo del perfil pueden diferir del estimador principal y se muestran por separado. Desactivar la opción vuelve al perfil condicional. Los análisis anteriores no se modificaron.

## Diseño

- Se utilizaron los mismos 22 sujetos, 114 franjas y 176 regiones del reloj por método en CS, M2 sin y M2 con corrección de fase. Se verificaron la identidad de las máscaras por hash, MID y TE frente a medula-real.csv.
- Para cada serie se recalculó hmrGC multirresolución con corte de grafos Julia CPU, máscara cortical y medular y los complejos alineados preservando la fase. Se usó una regularización espacial de 1. El mapa se calcula con todos los ecos. La retirada de ecos sirve de diagnóstico condicionado al mapa. No constituye una predicción independiente.
- Banda libre 0–200 ms, cuatro arranques, tres pasos por lado, prior espectral logarítmico de DE 0,35 y DE de frecuencia de 4 Hz para la curvatura local. Se conservan la línea dominante y las posiciones de los picos. No se elige el T2* mayor para identificar la grasa.
- Se exige convergencia y cruce de 3,84146 en ambos lados del perfil penalizado, sin descensos por debajo de −0,001. La penalización y la rejilla discreta hacen que el cierre sea un indicador experimental. Un perfil cerrado no basta para aceptar el ajuste.
- La columna before_profile usa el espectro individual anterior sin mapa. map_fixed usa hmrGC y conserva los pesos medulares de cada caso. map_refit incorpora también el reajuste espectral. El cambio de DE y del estimador principal corresponde al tratamiento de B₀. La prueba de perfiles modifica el diagnóstico de cierre.
- Se conservaron las definiciones previas de fiabilidad por componente y conjunta. Son criterios distintos. La columna all_components exige simultáneamente los tres dictámenes individuales. El criterio conjunto previo no equivale a esa intersección.

## Resultados reales

| Indicador | Antes | Con mapa y perfiles reajustados |
|---|---:|---:|
| Mediana T2* ligada (ms) | 1,128 | 1,244 |
| Mediana T2* poro (ms) | 16,111 | 16,754 |
| DE log ligada disponible | 1,057 | 0,896 |
| DE log poro disponible | 0,310 | 0,288 |
| DE no determinada ligada / poro | 112 / 12 | 73 / 14 |
| Fiables ligada / poro / conjunto | 22 / 73 / 18 | 32 / 102 / 25 |
| Perfiles cerrados ligada / poro | 389 / 164 | 457 / 212 |

Con el mapa y manteniendo los pesos fijos cerraron 454 perfiles de ligada y 211 de poro. El cambio absoluto mediano del T2* fue 4,72 % y 3,13 %, respectivamente. Se remuestrearon 10.000 veces las medianas de diferencias por sujeto, con pares finitos. En ligada la DE log bajó 0,0681 (755 pares, intervalo bootstrap del 95 % de −0,1311 a −0,0433 para la diferencia). En poro bajó 0,01135 (845 pares, −0,02315 a −0,00664). El menor valor de DE es condicional a los supuestos del campo. No establece exactitud en hueso real.

## Auditoría de las once alertas

Los cuatro desplazamientos de campo compatibles con intercambio desaparecieron. En 051300 y 120303 con M2 corregido y en 110936 con CS también desapareció la alerta global de calibración. En 111322 con CS la grasa llegó al techo. De los siete casos originales en el límite, 111322 con M2 corregido salió del límite. En total cuatro dejaron de tener alerta, siete siguen en revisión y no hubo alertas nuevas en el resto de calibraciones. Las siete pendientes afectan a 92 ajustes.

Las tolerancias de 4, 8 y 16 Hz dejaron las mismas siete alertas en las 66 calibraciones. Con la corrección relativa sin ancla quedaron diez. Eliminar una observación de B₀ atípica no valida la identidad de los componentes. En particular, el tiempo de grasa medular de 120303 con M2 corregido fue de 1,77 ms. Ningún ajuste de las once combinaciones pasó el criterio conjunto. Se conserva la información completa para revisar esos casos.

## Simulación y reproducción

Se repitieron los seis escenarios y doce semillas para espectros fijos y variables del banco anterior. Para cada una de las 144 adquisiciones se calculó hmrGC desde la señal compleja y luego se ajustaron los ocho sectores por separado. El simulador interactivo con gradiente utiliza el campo conocido. Este ensayo utilizó el mapa estimado.


Los 1.152 ajustes y sus óptimos de referencia convergieron. En la familia con pesos verdaderos fijos el error absoluto relativo mediano de ligada pasó de 1,046 % a 1,083 % y en poro de 1,715 % a 1,795 %. Con pesos variables pasó de 1,148 % a 1,199 % y de 2,075 % a 2,152 %. La mediana del error absoluto medio de campo por ROI fue de 0,88 y 1,04 Hz respectivamente. Los fiables conjuntos pasaron de 515 a 498. No hubo alertas de calibración. Cuatro estimaciones de poro aceptadas tuvieron errores superiores al 20 %. Las simulaciones originales tienen campo constante dentro de cada sector y médula y no incluyen intercambios impuestos. El mapa estimado introduce error en este escenario. El menor valor de incertidumbre en la cohorte no garantiza mayor exactitud.

### Qué significa el recuento de fiabilidad

En la cohorte real hay 32 regiones que superan la evaluación independiente de ligada, 102 de poro y 139 de grasa. Diez superan simultáneamente ambas aguas. Solo una supera las tres evaluaciones independientes, el sector S7 de 221657 en M2 sin corrección. De las 25 que superan el criterio conjunto histórico, 19 fallan algún control individual de ligada y 20 alguno de grasa. En particular, la prueba conjunta histórica evalúa el cambio ante retirada de ecos y frecuencia en poro. Las pruebas individuales hacen ese control por separado y exigen además el perfil de grasa para aceptarla. Mantener las dos métricas evita interpretar los 25 como identificaciones completas.

### Para reproducir el banco

Usar una carpeta de trabajo nueva en cada servicio y conservar la estructura tests-code y julia del módulo tricomponente. Incluir las rutas del servicio en PYTHONPATH. El script de intercambio es tests-code/benchmark_hmrgc_profiles.py.

1. En Tricomponente ejecutar el script con manifest. Generar sim/sim.jsonl con benchmark_spectra.py export. Desde sim leer sim.jsonl por entrada estándar de julia --project=../julia ../tests-code/export_b0.jl y guardar la salida en geom.jsonl.
2. Pasar manifest.json a la carpeta maps de Mapas T2 y los archivos sintéticos a sim. Desde maps ejecutar el script con real y desde sim con phantom. Devolver las dos carpetas con los mapas .npy al banco de Tricomponente.
3. Ejecutar el script con fit CS, fit M2_OFF y fit M2_ON. Guardar las salidas JSONL con el nombre del método. Para fit six y fit variable añadir el argumento 0 o 1 para separar semillas pares e impares y generar six0.jsonl, six1.jsonl, variable0.jsonl y variable1.jsonl.
4. Pasar por tubería la salida de sensitivity a julia --project=julia tests-code/audit_b0.jl y guardar sensitivity.txt.
5. Desde la raíz del repositorio ejecutar python core/api_modelo_tricomponente/tests-code/report_b0_profiles.py DIRECTORIO. Se requieren los CSV del experimento medula-055T. El archivo b0-perfiles.jsonl.gz retiene los pesos, tiempos y diferencias de coste en cada punto.
