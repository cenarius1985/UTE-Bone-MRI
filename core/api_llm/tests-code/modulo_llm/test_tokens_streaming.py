"""
Los tokens del streaming deben capturarse sea cual sea el proveedor.

El fallo que cubre: `_emitir` leía sólo `prompt_eval_count`/`eval_count` (los
nombres de Ollama) y sólo en el frame final. Los proveedores OpenAI-compatibles
(kimi, deepseek) mandan `tokens_input`/`tokens_output` en un frame INTERMEDIO,
así que su consumo quedaba en None y el panel de costos en cero — silenciosamente.
"""

import pytest


def _acumular(frames):
    """Réplica de la lógica de captura de `_emitir` (llm_service.py)."""
    tokens_input = tokens_output = None
    for frame in frames:
        if frame.get("tokens_input") is not None:
            tokens_input = frame["tokens_input"]
        if frame.get("tokens_output") is not None:
            tokens_output = frame["tokens_output"]
        if frame.get("done"):
            if frame.get("prompt_eval_count") is not None:
                tokens_input = frame["prompt_eval_count"]
            if frame.get("eval_count") is not None:
                tokens_output = frame["eval_count"]
            break
    return tokens_input, tokens_output


def test_openai_compat_tokens_en_frame_intermedio():
    """kimi/deepseek: `usage` viaja en un frame con done=False."""
    frames = [
        {"response": "hola", "done": False},
        {"response": "", "done": False, "tokens_input": 1200, "tokens_output": 340},
        {"response": " mundo", "done": False},
        {"response": "", "done": True},
    ]
    assert _acumular(frames) == (1200, 340)


def test_ollama_tokens_en_frame_final():
    """Ollama: nombres propios en el frame final."""
    frames = [
        {"response": "hola", "done": False},
        {"response": "", "done": True, "prompt_eval_count": 1480, "eval_count": 303},
    ]
    assert _acumular(frames) == (1480, 303)


def test_sin_tokens_queda_none_no_cero():
    """Sin datos del proveedor, None ('sin valorar') — nunca 0 ('gratis')."""
    assert _acumular([{"response": "x", "done": False}, {"response": "", "done": True}]) == (None, None)


def test_el_frame_final_no_borra_lo_ya_capturado():
    """El done sin contadores no debe pisar los tokens del frame intermedio."""
    frames = [
        {"response": "", "done": False, "tokens_input": 10, "tokens_output": 20},
        {"response": "", "done": True},
    ]
    assert _acumular(frames) == (10, 20)


@pytest.mark.parametrize("cero", [0])
def test_cero_es_un_valor_valido(cero):
    """0 tokens es un dato real: no debe confundirse con 'ausente'."""
    frames = [{"response": "", "done": True, "prompt_eval_count": cero, "eval_count": cero}]
    assert _acumular(frames) == (0, 0)
