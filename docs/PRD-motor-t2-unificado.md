# PRD · Motor complejo de T2* compartido

Objetivo. Comparar una ROI cortical y ocho sectores con la misma verosimilitud compleja, la misma médula y la misma banda libre. Preservar el análisis anterior y el historial. Activación explícita desde el perfil de parámetros.

1. Contrato y trazabilidad. Validar espectro, banda, fase, número de reinicios, dispersión de B₀ y semilla. Reutilizar las máscaras del extractor y exigir correspondencia de ecos. Sin sustitución silenciosa de señales.
2. Julia. Un bloque cortical por región y una sola observación medular. Ajustar T2* y amplitud de grasa, fases y frecuencias como parámetros de molestia. Ofrecer un pico o el espectro de seis picos de Mapas T2. Suavizar solo en modo reloj.
3. Incertidumbre. Calcular intervalos locales con la matriz conjunta, sensibilidad a perturbaciones por píxel del mapa, dispersión entre arranques y perfiles penalizados para ambas aguas. Marcar fallos, fronteras y soluciones ambiguas. Evitar afirmar que una DE supuesta equivale a calibración del mapa.
4. Integración. Perfil compartido, petición y respuesta de Análisis T2 y banco, comparación visible por región. Proteger perfiles antiguos y la ejecución sin fase.
5. Aceptación. Comparar con el caso anterior sobre idénticos ecos en fantomas homogéneos y variables, CS y M2. Medir error, anchura, cobertura, convergencia y estabilidad. Comprobar la API y el frontend. No sobrescribir estudios ni promover automáticamente una variante por reducir su intervalo.
