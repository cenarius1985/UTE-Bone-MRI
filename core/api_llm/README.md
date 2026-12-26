# Optional inference gateway / Pasarela de IA opcional

The service exposes a per-user provider catalog, connection checks, streaming, analysis history and usage reporting. It never installs a language model. Ollama and LM Studio are external servers using an OpenAI-compatible API root ending in /v1. See the [connection guide](../../windows/README.md).

Cada usuario configura su servidor en Modelo de IA. Guarda la URL, prueba la conexión y elige un identificador del catálogo. La disponibilidad de la pasarela en /health es independiente de la disponibilidad del modelo. Consulta la [guía en español](../../windows/README.es.md).

Run the service tests inside its image with `python -m pytest -q tests-code`.
