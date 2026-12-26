# Espectro de grasa medular individual a 0,55 T

## Uso

En Banco T2 o Análisis T2 activa el motor complejo con bandas libres. Selecciona **Seis picos · pesos individuales desde médula** y activa la comparación con seis picos fijos. Requiere muestras complejas, una ROI medular y al menos ocho ecos únicos. El banco permite generar un espectro alternativo conocido. La primera ejecución incluye la comparación y las demás repiten el modelo principal. Los análisis históricos permanecen intactos.

## Qué se estima

Se mantienen las seis posiciones relativas de Mapas T2. La calibración estima exclusivamente en médula un T2* para agua y otro para grasa, sus amplitudes, fase inicial, B₀ y cinco razones de pesos respecto a la línea dominante. Se normalizan los pesos a suma uno. Una penalización gaussiana sobre los cambios logarítmicos de las razones usa DE 0,35 configurable. Esta elección es experimental. Los pesos se comparten por sujeto, reconstrucción, ROI medular y ecos. Entre reconstrucciones se vuelven a medir para evitar transferir errores de fase.

El ajuste cortical vuelve a estimar un tiempo de grasa común con la médula. Las posiciones de los picos permanecen fijas. La incertidumbre local conjunta incluye derivadas de los cinco parámetros espectrales, su regularización, la frecuencia, el campo y los tiempos. Se cuenta la señal medular una sola vez. Es una aproximación local en los pesos calibrados. Los perfiles se calculan a pesos fijos. La columna fixed_sd aísla el efecto de mantener los pesos fijos en ese mismo óptimo. Los intervalos abiertos y las DE indeterminadas se mantienen en el detalle.

## Asignación de la grasa

El bicomponente de magnitud tiene una simetría al intercambiar las dos componentes. Cuando se solicita ancla medida y existe fase coincidente, Julia contrasta las dos asignaciones mediante la señal medular compleja, optimizando escala, fase y B₀. Exige error cuadrático relativo inferior a 0,2, mejora relativa superior al 10 %, diferencia superior a 10⁻⁶ y campo interior dentro de media separación respecto a la referencia. Se excluye el bicomponente cuando la fase es ambigua. Puede quedar el respaldo mono histórico como referencia de ventana, que no se congela. Sin fase verificable, la vía histórica de magnitud conserva el mayor por convención con aviso explícito. El modo fijo declarado no se altera. La prueba de regresión de banda libre congela grasa de 25 ms con agua de 55 ms.

El motor de pesos individuales marca para revisión tiempos en los extremos y diferencias de B₀ respecto a la referencia de al menos media separación dominante (39,81 Hz a 0,55 T). Sin mapa la referencia es 0 Hz. Estos controles exploratorios se añadieron después de revisar la cohorte. Un campo real desplazado también puede dispararlos. No demuestran un intercambio. Las componentes y el ajuste conjunto pierden fiabilidad si se activa alguna alerta. La exclusión por calibración afecta solo al modelo individual.

## Cohorte y validación

Se compararon 290 regiones por método (114 franjas y 176 sectores) en CS, M2 sin y con corrección de fase. Se verificaron las máscaras cortical y medular por hash, los MID y TE frente al banco anterior. Cada región se ajustó de forma independiente, con banda de 0 a 200 ms, cuatro arranques, una ejecución y tres pasos de perfil por lado. Durante la predicción de cada eco retirado se recalibraron los pesos, la normalización y la fase inicial solo con los demás ecos. La ganancia es 100 × (1 − RMSE individual / RMSE fijo). El RMSE equilibrado da el mismo peso a los errores cuadráticos de cortical y médula.

Las 66 calibraciones convergieron. En 7 la grasa resultó más corta. En 3 de ellas el agua llegó al techo y en 4 el campo fue sospechoso. Otras 4 llegaron al techo de grasa. Las 11 alertas incluyen 143 regiones. No se interpreta el orden de los tiempos como identidad demostrada.

| Medida | Seis fijos | Individual |
|---|---:|---:|
| T2* ligado mediano (ms) | 1,113 | 1,128 |
| T2* de poro mediano (ms) | 16,214 | 16,111 |
| DE log ligada mediana disponible | 1,080 | 1,057 |
| DE log poro mediana disponible | 0,315 | 0,310 |
| DE indeterminadas ligada / poro | 111 / 12 | 112 / 12 |
| Perfiles cerrados ligada / poro | 381 / 157 | 389 / 164 |
| Fiables ligada / poro / conjunto antes de alertas | 27 / 78 / 18 | 26 / 78 / 18 |
| Fiables ligada / poro / conjunto tras alertas | 27 / 78 / 18 | 22 / 73 / 18 |
| Fiables en las 727 regiones sin alerta | 22 / 74 / 17 | 22 / 73 / 18 |

La mejora equilibrada mediana por región fue 0,50 % (502 de 870). La reducción mediana entre sujetos fue 0,87 % con intervalo bootstrap del 95 % de −0,79 a 2,17 %. Se remuestrearon las 22 medianas de sujeto 10.000 veces. Para la DE log se usaron solo diferencias de pares finitos. En ligada la mediana por sujeto cambió −0,00466 [−0,01418, −0,00200] en 753 pares y en poro aproximadamente 0 [−0,00075, 0,00014] en 855 pares. Las regiones se solapan entre métodos y particiones. Los 870 ajustes no son observaciones independientes.

## Simulador

Se generaron 144 adquisiciones con ocho sectores, seis escenarios y doce semillas para cada familia. Las dos familias comparten el modelo de señal del estimador. Los pesos variables proceden de una distribución con la misma DE que la regularización, por lo que el escenario es favorable. Los cambios de error absoluto relativo mediano de fijo a individual fueron 1,66 % a 1,15 % en ligada y 2,90 % a 2,08 % en poro con pesos variables. La cobertura de intervalos cerrados sobre el total de poro subió de 86,6 % a 91,5 %. Con verdad fija los errores fueron 1,04 % a 1,05 % y 1,65 % a 1,72 %. Con pesos variables hubo tres estimaciones de poro aceptadas con error superior al 20 % en individual y una en fijo.

Se recomienda mantener seis picos fijos como referencia y usar la opción individual para sensibilidad. La calibración no prueba que cada pico sea identificable ni valida los tiempos del hueso real.

## Reproducción

Dentro del servicio, con PYTHONPATH=.:src:tests-code, ejecutar desde la raíz del módulo. Los comandos leen los datos y escriben únicamente las salidas del banco.

```sh
for arm in CS M2_OFF M2_ON; do
  python tests-code/benchmark_lowfield.py "$arm" marrow > "$arm.jsonl"
done
python tests-code/benchmark_lowfield.py audit > audit.jsonl
for truth in six variable; do
  python tests-code/benchmark_spectra.py "$truth" marrow > "$truth.jsonl"
done
python tests-code/benchmark_spectra.py audit > audit_sim.jsonl
```

Desde la raíz del repositorio ejecutar `python core/api_modelo_tricomponente/tests-code/report_marrow.py DIRECTORIO_JSONL`. La hoja Calibraciones identifica cada sujeto y reconstrucción. Los pesos siguen el orden −3,80, −3,40, −2,60, −1,94, −0,39 y +0,60 ppm. BW corresponde a ligada y PW a poro. Las DE log son adimensionales.
