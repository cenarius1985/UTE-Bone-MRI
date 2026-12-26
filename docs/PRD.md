# Índice de PRD

Cada PRD describe el alcance y los criterios de aceptación de un módulo. Los documentos de `core/` viven junto al servicio correspondiente. Los de `docs/` cubren flujos compartidos. Las propuestas de cada etapa pueden incluir trabajo pendiente. Consulta el código de la rama y las validaciones enlazadas para comprobar el alcance implementado.

| Etapa | Documento | Alcance |
| --- | --- | --- |
| 01 | [Migración integral a Julia y CUDA.jl](PRD-julia-integral.md) | Servicios, motores, compatibilidad y pruebas CPU/GPU. |
| 02 | [RawData y alineación](../core/PRD-RawData-Alineacion-Julia.md) | Lectura multieco, registro y preservación de fase. |
| 03 | [Reconstrucción en Julia](../core/api_reconstruccion_radial/PRD-Julia.md) | Radial, cartesiana, libre y contratos de salida. |
| 04 | [Mapas T2* y segmentación](../core/PRD-Mapas-Segmentacion-Julia.md) | Ajuste por píxel, máscaras y optimización. |
| 05 | [Preparación y recuperación de B₀](PRD-preparacion-B0.md) | Verificación tras reconstruir, caché, cobertura y recuperación. |
| 06 | [Análisis T2* en Julia](../core/api_modelo_tricomponente/PRD-T2-Julia.md) | Ajuste, recálculo y banco sintético. |
| 07 | [ROI reutilizables](PRD-ROI-reutilizables.md) | Biblioteca, geometría, sectores y repeticiones. |
| 08 | [Motor complejo compartido](PRD-motor-t2-unificado.md) | Análisis cortical, médula, ocho sectores y perfiles. |
| 09 | [English / Español](PRD-i18n.md) | Traducción, pruebas y mantenimiento de idiomas. |

## Evidencia y guías de implementación

- [Validación de la migración](qa/julia-integral.md) y [Graph Cuts multirresolución](qa/graph-multires.md).
- [Espectro de grasa](qa/espectro-055T.md), [calibración medular](qa/medula-055T.md) y [perfiles con B₀](qa/b0-perfiles.md).
- [Banco de pruebas](runbooks/banco-de-pruebas-modelo-t2.md), [automatización del análisis](runbooks/automatizacion-analisis-t2.md) y [procedimientos anteriores](runbooks/).

Al añadir un PRD, enlázalo aquí y registra los criterios de aceptación, las pruebas ejecutadas y las limitaciones conocidas. Mantén los datos individuales de sujetos y los archivos de adquisición fuera de los documentos públicos.

[Volver al proyecto](../README.md)
