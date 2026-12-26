# Espectro de grasa a 0,55 T y precisión de los tiempos de agua

[Libro filtrable](espectro-055T.xlsx) · [Cohorte](espectro-real.csv) · [Control de frecuencia](espectro-control.csv) · [Simulación](espectro-simulador.csv)

## Qué permiten concluir los datos

Seis picos mejora la predicción principalmente en médula y reduce la incertidumbre local del agua ligada. En cortical, la ventaja predictiva típica es pequeña y sensible a la frecuencia del pico único. La precisión local del agua de poro no muestra una mejora clara por sujeto. La prueba compara dos formas espectrales predefinidas. No estima libremente las seis frecuencias ni los seis pesos, ni demuestra que los seis picos se resuelvan por separado.

![Medianas por sujeto de la mejora predictiva y del cambio de incertidumbre](espectro-055T.png)

Cada punto es la mediana individual de los pares disponibles y cada rombo resume los sujetos. A la izquierda, valores positivos favorecen seis picos. A la derecha, valores negativos indican menor incertidumbre con seis picos. Los colores identifican las dos frecuencias usadas para el modelo de un pico.

## Diseño pareado

Los 22 sujetos aportan 114 regiones de franjas y 176 sectores por reconstrucción. Se ajustaron independientemente las 870 regiones de CS y M2 con y sin corrección de fase. Se verificaron coordenadas mediante huella de cortical y médula, segmentación, TE, MID, carpeta y resultados previos. Se reprodujeron los 870 veredictos conjuntos y los tiempos y veredictos previos de ambas aguas con seis picos. Los ajustes del banco no se insertaron en el historial de sujetos.

Se emplearon fase compleja, B₀ ajustado, banda libre 0–200 ms, cuatro arranques, semilla 42, tres pasos por lado del perfil y los controles vigentes. Cada modelo inicializa fase y B₀ a partir de su propia predicción con las mismas semillas y tiempos iniciales. El espectro de seis picos usa las posiciones −3,80, −3,40, −2,60, −1,94, −0,39 y 0,60 ppm y los pesos normalizados del proyecto. Ambos modelos ajustan un tiempo de grasa. El pico único de referencia usa 82 Hz. El control usa 79,6199 Hz, la magnitud del desplazamiento de −3,4 ppm para la constante del código y 0,55 T.

Para cada TE se retiran las muestras de cortical y médula, se recalculan la referencia de fase y la normalización solo con los ecos retenidos y se ajusta desde cero. El eco omitido se evalúa en esa misma referencia. Este análisis difiere del control habitual de estabilidad que usa una inicialización con el ajuste completo. La cifra equilibrada es la raíz de la media de los errores cuadráticos normalizados de cortical y médula con peso 50/50. La mejora porcentual es 100 × (1 − error de seis / error de uno). Se exige que los dos modelos converjan y predigan todos los ecos. El conteo de victorias incluye diferencias muy pequeñas. El umbral descriptivo del 10 % no es una prueba de significación.

## Predicción en sujetos

| Señal | Seis picos gana frente a 82 Hz | Mejora mediana | Seis picos gana frente a 79,62 Hz | Mejora mediana |
|---|---:|---:|---:|---:|
| Equilibrada | 733/870 | 10,13 % | 610/870 | 4,15 % |
| Cortical | 519/870 | 0,96 % | 492/870 | 0,11 % |
| Medular | 735/870 | 20,79 % | 604/870 | 8,96 % |

Frente a 82 Hz, cortical y médula favorecieron ambas a seis picos en 448 casos y discreparon en 358. La mejora equilibrada superó el 10 % en 438 casos. Al cambiar a 79,62 Hz, 145 de las 870 regiones cambiaron de modelo preferido. Las mejoras medianas equilibradas de CS, M2 sin corrección y M2 con corrección frente a 82 Hz fueron 7,59 %, 8,60 % y 12,44 %. Estas diferencias describen la comparación de espectros dentro de cada reconstrucción.

## Incertidumbre de las aguas

| Medida | Ligada, 1 pico | Ligada, 6 picos | Poro, 1 pico | Poro, 6 picos |
|---|---:|---:|---:|---:|
| T2* mediano (ms) | 1,121 | 1,113 | 15,860 | 16,214 |
| DE log mediana disponible | 1,222 | 1,080 | 0,314 | 0,315 |
| DE indeterminada | 139 | 111 | 15 | 12 |
| Intervalo local cerrado | 559 | 606 | 698 | 710 |
| Perfil cerrado | 315 | 381 | 120 | 157 |
| Criterio de componente superado | 27 | 27 | 63 | 78 |

Los cocientes y diferencias se calcularon por par antes de resumirlos. Para la incertidumbre, se exigió DE finita en ambos modelos. Se tomó la mediana de las diferencias dentro de cada sujeto y se remuestrearon 22 sujetos con reemplazo 10.000 veces. Los intervalos percentiles del 95 % son exploratorios. La hoja Pareados incluye además análisis restringidos por reconstrucción, geometría y exclusión de dos sujetos con trayectorias mixtas.

- Ligada, 716 pares. La diferencia de DE log (seis menos uno) fue −0,0694 [−0,1355, −0,0397]. Permanecen 111 DE indeterminadas con seis picos. Solo 26 casos pasaron el control de ligada en ambos modelos.
- Poro, 845 pares. Diferencia −0,0012 [−0,0064, 0,0005]. Pasaron 54 casos con ambos, 24 solo con seis y 9 solo con uno. Los cambios de clasificación dependen también de perfil, amplitud y sensibilidad. El criterio conjunto pasó de 13 a 18.
- El cambio absoluto mediano de los tiempos entre modelos fue 8,83 % en ligada y 3,16 % en poro. Se superó el 20 % de cambio en 281 y 135 regiones respectivamente. Un cambio entre modelos no equivale a error frente a un valor verdadero.

## Simulador

Se cruzaron dos espectros generadores y dos modelos de ajuste en 144 series de ocho sectores con 12 semillas por escenario y espectro. Las 1.152 señales regionales incluyen cuatro patrones de TE observados en los sujetos (11, 12, 15 y 16 ecos), ruido alto y poro constante. Se recuperó el espectro generador en 1.152/1.152 comparaciones equilibradas y 1.151/1.152 corticales. El simulador usa las mismas dos familias del ajuste. La identificación en este banco idealizado no acredita esa exactitud en hueso real.

| Generado | Ajustado | Error absoluto relativo mediano BW | Error absoluto relativo mediano PW |
|---|---|---:|---:|
| Uno | Uno | 1,06 % | 1,71 % |
| Uno | Seis | 3,64 % | 11,91 % |
| Seis | Uno | 6,41 % | 10,91 % |
| Seis | Seis | 1,04 % | 1,65 % |

Con seis picos generados y un pico ajustado, la cobertura del intervalo local del 95 % de poro cayó de 93,4 % a 73,1 %. Con un pico generado y seis ajustados, 24 de los 196 ajustes de poro aceptados superaron el 20 % de error. La fiabilidad numérica debe acompañarse de una comprobación de sensibilidad al espectro.

## Uso y reproducción

En Banco T2, activar el motor complejo y Comparar uno y seis picos. Para el fantoma elegir por separado el espectro generado. La primera ejecución produce la comparación. Las repeticiones adicionales corresponden al espectro principal. La opción está desactivada inicialmente para preservar el flujo existente.

En el entorno del servicio ejecutar tests-code/benchmark_lowfield.py METODO 3 4 1 22 1 para CS, M2_OFF y M2_ON y guardar la salida en spectra_METODO.jsonl. Repetir con METODO dominant para dom_METODO.jsonl. Ejecutar tests-code/benchmark_spectra.py con single y six para spectra_single.jsonl y spectra_six.jsonl. Desde la raíz ejecutar python core/api_modelo_tricomponente/tests-code/report_spectra.py DIRECTORIO. El informe usa los resultados anteriores de componentes para comprobar la reproducción.
