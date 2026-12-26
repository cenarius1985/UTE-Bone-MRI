# PRD de migración científica a Julia y CUDA.jl

**Actualización** · [Graph Cuts multirresolución y control de incertidumbre](qa/graph-multires.md). Este informe anterior describe el prototipo de una sola escala.

## Objetivo
Reducir el tiempo por estudio manteniendo la señal compleja, los TE efectivos, las máscaras y los contratos de las API. El trabajo se realiza sobre copias o montajes de lectura. La referencia de producción sigue disponible. Una diferencia científica impide el cambio de motor predeterminado.

## Etapas y aceptación

1. Inventariar motores y medir lectura, tiempo en frío y en caliente, memoria y errores de los 22 estudios vigentes. Separar el tiempo de compilación. Registrar hardware y configuración.
2. Implementar Dixon multieco en Julia CPU sobre la máscara. Resolver amplitudes complejas con espectro multipeak y R2* compartido. Estimar campo con regularización espacial mediante cortes de grafo. Mantener hmrGC seleccionable.
3. Evaluar las hipótesis de campo y decaimiento en CUDA.jl. Conservar el corte en CPU. Limitar memoria por lote y rechazar CUDA no disponible. Exponer el motor y parámetros por API e interfaz.
4. Comparar campo, PDFF, R2*, fase, T2*, residuos y PI cortical y medular por sujeto. Contrastar PI frente a Po con los mismos pares válidos y TE. Documentar 8 ms por separado. Exigir igualdad de máscara y TE. Para autorizar sustitución exigir equivalencia numérica a la referencia dentro de la precisión de almacenamiento o revisión científica explícita de las diferencias.
5. Tricomponente. Acelerar poblaciones de parámetros, múltiples ROI e inicializaciones. Preservar ruido, restricciones, incertidumbre y ajuste final. Comparar frente al optimizador original con semillas fijas.
6. Simulación. Lotes reproducibles Monte Carlo y bootstrap, con ruido multicanal, comparación de sesgo y dispersión y validación contra el ajuste.
7. UTE. Reutilizar KomaMRI y mantener PyPulseq. Validar tiempos, gradientes, ADC, trayectoria y archivo de salida antes de cambiar el valor predeterminado.
8. Estadísticas. Mover cálculos masivos a Julia. Mantener formatos de Excel, informes, rutas y nombres de archivos. Verificar percentiles, histogramas, SNR y residuos.
9. Compartir kernels y pruebas entre servicios. Evitar divergencias sin acoplar sus entornos de paquetes.
10. Docker. Reutilizar workers calientes, cachés y memoria. Medir concurrencia, limitar VRAM y comprobar reinicio, CPU sin GPU y selección de motores. Evaluar sysimage solo si la compilación justifica su coste.

## Entrega y reversión
Versionar código, informe y pruebas reproducibles. Mantener los motores previos para revertir por configuración. No publicar versiones experimentales como equivalentes ni sobrescribir resultados de pacientes. Las API, el almacenamiento y la presentación conservan sus contratos.

## Seguimiento

[Resultados por etapa, pruebas y limitaciones](qa/julia-integral.md). Se completó la equivalencia del corte multirresolución en la actualización posterior.
