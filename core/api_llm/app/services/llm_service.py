"""
Orquestación de inferencia LLM.

Combina: validación → llamada a Ollama → persistencia disco → Parse.
Toda la lógica de dominio vive acá; los route handlers son thin wrappers.
"""

import logging
import sys
import time
from datetime import datetime
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from app.core.config import (
    DEFAULT_SYSTEM_PROMPT,
    DEFAULT_TEMPERATURE,
    DEFAULT_TIMEOUT_S,
    DEFAULT_TOP_P,
    LLM_MODEL,
    MAX_INPUT_TOKENS,
    MAX_OUTPUT_TOKENS,
    TIMEZONE,
)
from app.core.llm_job_manager import LLMJob, llm_job_manager
from app.core.storage import write_job_artifacts
from app.schemas.analyze import AnalyzeParams, AnalyzeRequest
from app.core.config import PROVIDER_LOCAL
from app.services import ollama_client, parse_service
from app.services import provider_config_service, usage_service
from app.services.providers import perfiles, registry


logger = logging.getLogger(__name__)


class LLMServiceError(Exception):
    pass


# ── Helpers ──────────────────────────────────────────────────────────────────


def _resolve_model(params: Optional[AnalyzeParams]) -> str:
    return (params.model if params and params.model else LLM_MODEL)


def _resolver_destino(
    params: Optional[AnalyzeParams],
    user_id: Optional[str],
) -> Tuple[str, str]:
    """
    A qué proveedor y con qué modelo se atiende esta petición — D3 del runbook.

    Precedencia, de más a menos prioritaria:

        1. params.model del request   un consumidor puede forzar; es la excepción
        2. lo que el usuario dejó activo en Ajustes
        3. LLM_MODEL del entorno      el default histórico, siempre local

    Si el request fuerza un modelo se respeta, pero NO se adivina el proveedor a
    partir del nombre: se usa el que el usuario tenga activo. Deducirlo del ID
    sería frágil —los nombres no llevan marca de proveedor y cambian— y elegir
    mal el proveedor da un 404 desconcertante.

    Ante cualquier problema leyendo la configuración se cae al local. Que Parse
    esté caído no debe impedir un análisis; simplemente se hace con el modelo de
    casa.

    Returns:
        (provider, model)
    """
    modelo_forzado = params.model if params and params.model else None

    try:
        activo = provider_config_service.get_activo(user_id)
    except Exception as exc:
        logger.warning(
            "No se pudo leer la configuración activa (%s); se usa el local.", exc
        )
        return PROVIDER_LOCAL, modelo_forzado or LLM_MODEL

    provider = activo.get("provider_activo") or PROVIDER_LOCAL

    if modelo_forzado:
        return provider, modelo_forzado

    if provider == PROVIDER_LOCAL:
        return PROVIDER_LOCAL, activo.get("modelo_activo") or LLM_MODEL

    # Remoto sin modelo elegido: se usa el perfil alto de ese proveedor, que es
    # la política de "modo más capaz" (D5).
    modelo = activo.get("modelo_activo") or perfiles.modelo_alto(provider)
    if not modelo:
        logger.warning(
            "Proveedor %s activo sin modelo ni perfil alto; se usa el local.", provider
        )
        return PROVIDER_LOCAL, LLM_MODEL
    return provider, modelo


def _abrir_proveedor(
    params: Optional[AnalyzeParams],
    user_id: Optional[str],
) -> Tuple[Any, str, str, Optional[Dict[str, Any]]]:
    """
    Devuelve el proveedor listo para usar, aplicando el fallback de D4.

    Si el proveedor activo es remoto y no se puede abrir —sin clave, no
    implementado, config rota—, se cae al LOCAL y se devuelve el detalle del
    fallback. NUNCA en silencio: el llamante está obligado a propagarlo, porque
    el texto lo habrá generado un modelo distinto del que el usuario eligió.

    Returns:
        (proveedor, provider_name, model, info_fallback | None)
    """
    provider, model = _resolver_destino(params, user_id)

    if provider == PROVIDER_LOCAL:
        return registry.get_provider(PROVIDER_LOCAL, user_id), provider, model, None

    try:
        return registry.get_provider(provider, user_id), provider, model, None
    except Exception as exc:
        if not LLM_MODEL:
            raise
        logger.warning("Fallback a local desde %s: %s", provider, exc)
        return (
            registry.get_provider_local(),
            PROVIDER_LOCAL,
            LLM_MODEL,
            {
                "fallback": True,
                "fallback_desde": provider,
                "fallback_motivo": str(exc),
            },
        )


def _aplicar_perfil_alto(
    provider: str, model: str, gen_params: Dict[str, Any]
) -> Dict[str, Any]:
    """
    Aplica el perfil de "modo alto" (D5): razonamiento y techo de salida.

    POR QUÉ IMPORTA
    ---------------
    Elegir el modelo tope no basta. Medido contra las APIs reales:
    claude-opus-4-8 NO razona por defecto (thinking_tokens = 0) y hay que
    pedírselo con `thinking: {"type": "adaptive"}`. Sin esto, se estaría pagando
    el modelo más caro y recibiendo respuestas sin razonar — que es
    exactamente lo que este módulo existe para evitar.

    DeepSeek y Gemini sí razonan solos, así que su `extra` está vacío a
    propósito.

    El `max_tokens` del perfil sólo se aplica si el llamante no pidió uno: un
    consumidor que pide 200 tokens sabe lo que quiere. Pero se sube el techo
    global, porque razonar consume mucho y con el default (2048) los modelos se
    gastan el presupuesto pensando y devuelven vacío.
    """
    perfil = perfiles.perfil(provider)
    if not perfil or perfil.modelo != model:
        # Modelo forzado por el llamante o proveedor sin perfil: no se le
        # imponen parámetros que quizá no acepte.
        return gen_params

    salida = dict(gen_params)
    if perfil.extra:
        salida["extra"] = perfil.extra
    if not salida.get("max_tokens") or salida["max_tokens"] < perfil.max_tokens:
        salida["max_tokens"] = perfil.max_tokens
    return salida


async def _generar_con_fallback(
    *,
    params: Optional[AnalyzeParams],
    user_id: Optional[str],
    prompt: str,
    system: Optional[str],
    gen_params: Dict[str, Any],
) -> Tuple[Dict[str, Any], str, str, Dict[str, Any]]:
    """
    Genera con el proveedor activo y, si es remoto y falla, reintenta en local.

    El fallback cubre DOS momentos distintos, y hacen falta los dos:
      · al abrir el proveedor  → no hay clave, no está implementado…
      · al generar             → cuota agotada, timeout, API caída…

    Cubrir sólo el primero dejaría fuera justo los fallos que ocurren en
    producción, que son los de la llamada.

    Returns:
        (resultado, provider_usado, model_usado, info_fallback)
        `info_fallback` siempre trae la clave `fallback` (bool).
    """
    proveedor, provider, model, fb = _abrir_proveedor(params, user_id)
    info: Dict[str, Any] = fb or {"fallback": False}
    gen_params = _aplicar_perfil_alto(provider, model, gen_params)

    try:
        resultado = await proveedor.generate(
            model=model, prompt=prompt, system=system,
            timeout_s=DEFAULT_TIMEOUT_S, **gen_params,
        )
        return resultado, provider, model, info
    except Exception as exc:
        if not LLM_MODEL or provider == PROVIDER_LOCAL:
            # El local es el último recurso: si falla, no hay a dónde caer y el
            # error tiene que salir tal cual.
            raise
        logger.warning("Fallback a local: %s falló generando (%s)", provider, exc)
        local = registry.get_provider_local()
        resultado = await local.generate(
            model=LLM_MODEL, prompt=prompt, system=system,
            timeout_s=DEFAULT_TIMEOUT_S, **gen_params,
        )
        return resultado, PROVIDER_LOCAL, LLM_MODEL, {
            "fallback": True,
            "fallback_desde": provider,
            "fallback_motivo": str(exc)[:300],
        }


def _build_system(params: Optional[AnalyzeParams]) -> Optional[str]:
    if params is None or params.use_default_system:
        base = DEFAULT_SYSTEM_PROMPT
    else:
        base = ""
    extra = (params.extra_system if params else None) or ""
    combined = (base + ("\n\n" + extra if extra else "")).strip()
    return combined or None


def _estimate_tokens(text: str) -> int:
    """Estimación grosera (4 chars/token en promedio para texto latino)."""
    return max(1, len(text) // 4)


def _enforce_input_cap(prompt: str) -> None:
    est = _estimate_tokens(prompt)
    if est > MAX_INPUT_TOKENS:
        raise LLMServiceError(
            f"prompt demasiado largo: ~{est} tokens estimados "
            f"> MAX_INPUT_TOKENS ({MAX_INPUT_TOKENS})"
        )


def _resolve_params(params: Optional[AnalyzeParams]) -> Dict[str, Any]:
    """Resuelve los parámetros de generación aplicando defaults."""
    return {
        "temperature": (
            params.temperature if params and params.temperature is not None
            else DEFAULT_TEMPERATURE
        ),
        "top_p": (
            params.top_p if params and params.top_p is not None
            else DEFAULT_TOP_P
        ),
        "max_tokens": (
            min(params.max_tokens, MAX_OUTPUT_TOKENS)
            if params and params.max_tokens is not None
            else MAX_OUTPUT_TOKENS
        ),
        "stop": params.stop if params and params.stop else None,
    }


def _build_metadata(
    *,
    job_id: str,
    source: str,
    model: str,
    prompt: str,
    response_text: str,
    tokens_input: Optional[int],
    tokens_output: Optional[int],
    latency_ms: float,
    consumer_ref: Optional[str],
    parse_object_id: Optional[str],
    status: str,
    started_at: datetime,
    completed_at: datetime,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "job_id": job_id,
        "source": source,
        "model": model,
        "consumer_ref": consumer_ref,
        "status": status,
        "tokens_input": tokens_input,
        "tokens_output": tokens_output,
        "latency_ms": round(latency_ms, 2),
        "parse_object_id": parse_object_id,
        "created_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "prompt_preview": prompt[:200],
        "response_preview": response_text[:200] if response_text else None,
        "error": error,
    }


# ── Operaciones principales ──────────────────────────────────────────────────


async def run_sync(
    request: AnalyzeRequest,
    source: str,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Análisis sincrónico end-to-end. Devuelve el dict listo para AnalyzeResponse.
    """
    _enforce_input_cap(request.prompt)
    model = _resolve_model(request.params)
    system = _build_system(request.params)
    gen_params = _resolve_params(request.params)
    consumer_ref = (request.context or {}).get("consumer_ref") if request.context else None

    job = llm_job_manager.create(
        source=source,
        model=model,
        prompt_preview=request.prompt[:200],
        consumer_ref=consumer_ref,
    )
    llm_job_manager.mark_running(job.job_id)

    started_at = datetime.now(tz=TIMEZONE)
    t0 = time.perf_counter()
    try:
        result, provider_usado, model, fb = await _generar_con_fallback(
            params=request.params, user_id=user_id, prompt=request.prompt,
            system=system, gen_params=gen_params,
        )
    except Exception as exc:
        llm_job_manager.mark_failed(job.job_id, str(exc))
        raise

    latency_ms = (time.perf_counter() - t0) * 1000.0
    completed_at = datetime.now(tz=TIMEZONE)

    response_text = result["response"]
    tokens_input = result.get("tokens_input")
    tokens_output = result.get("tokens_output")

    parse_oid: Optional[str] = None
    if request.persist:
        parse_oid = await parse_service.save_analysis(
            job_id=job.job_id,
            source=source,
            model=model,
            prompt=request.prompt,
            consumer_ref=consumer_ref,
            tokens_input=tokens_input,
            tokens_output=tokens_output,
            latency_ms=latency_ms,
            status="completed",
        )

        metadata = _build_metadata(
            job_id=job.job_id, source=source, model=model,
            prompt=request.prompt, response_text=response_text,
            tokens_input=tokens_input, tokens_output=tokens_output,
            latency_ms=latency_ms, consumer_ref=consumer_ref,
            parse_object_id=parse_oid, status="completed",
            started_at=started_at, completed_at=completed_at,
        )
        try:
            await write_job_artifacts(
                job.job_id,
                prompt=request.prompt,
                response=response_text,
                metadata=metadata,
                context=request.context,
            )
        except Exception as exc:
            logger.warning("Persistencia disco falló para %s: %s", job.job_id, exc)

    llm_job_manager.mark_completed(
        job.job_id,
        response=response_text,
        tokens_input=tokens_input,
        tokens_output=tokens_output,
        latency_ms=latency_ms,
        parse_object_id=parse_oid,
    )

    # Consumo: se apunta el proveedor y modelo que respondieron DE VERDAD. Tras
    # un fallback, imputar el gasto al proveedor pedido se lo cargaria a quien
    # no lo tuvo — y encima al que fallo, que no cobro nada.
    await usage_service.registrar(
        user_id=user_id, provider=provider_usado, model=model,
        tokens_input=tokens_input, tokens_output=tokens_output,
        job_id=job.job_id, fallback=bool(fb.get("fallback")),
    )

    return {
        "job_id": job.job_id,
        # `model` y `provider` son los que respondieron DE VERDAD, no los que se
        # pidieron: tras un fallback no coinciden, y esa diferencia es
        # justamente lo que hay que poder ver.
        "model": model,
        "provider": provider_usado,
        "response": response_text,
        "tokens_input": tokens_input,
        "tokens_output": tokens_output,
        "latency_ms": round(latency_ms, 2),
        "parse_object_id": parse_oid,
        "persisted": request.persist,
        "fallback": bool(fb.get("fallback")),
        "fallback_desde": fb.get("fallback_desde"),
        "fallback_motivo": fb.get("fallback_motivo"),
    }


async def run_async(
    request: AnalyzeRequest,
    source: str,
    user_id: Optional[str] = None,
) -> LLMJob:
    """
    Crea un job y devuelve el handle PENDING. El caller debe agendar
    `run_async_task(job.job_id, request, source)` como background task.
    """
    _enforce_input_cap(request.prompt)
    model = _resolve_model(request.params)
    consumer_ref = (request.context or {}).get("consumer_ref") if request.context else None
    job = llm_job_manager.create(
        source=source,
        model=model,
        prompt_preview=request.prompt[:200],
        consumer_ref=consumer_ref,
    )
    return job


async def run_async_task(
    job_id: str,
    request: AnalyzeRequest,
    source: str,
    user_id: Optional[str] = None,
) -> None:
    """Ejecuta la inferencia para un job ya creado por `run_async`."""
    job = llm_job_manager.get(job_id)
    if job is None:
        logger.error("run_async_task: job %s no encontrado en memoria", job_id)
        return

    llm_job_manager.mark_running(job_id)
    started_at = datetime.now(tz=TIMEZONE)
    t0 = time.perf_counter()

    try:
        system = _build_system(request.params)
        gen_params = _resolve_params(request.params)
        proveedor, _prov, _mod, _fb = _abrir_proveedor(request.params, user_id)
        result = await proveedor.generate(
            model=job.model,
            prompt=request.prompt,
            system=system,
            timeout_s=DEFAULT_TIMEOUT_S,
            **gen_params,
        )
    except Exception as exc:
        llm_job_manager.mark_failed(job_id, str(exc))
        logger.exception("Job LLM %s falló: %s", job_id, exc)
        return

    latency_ms = (time.perf_counter() - t0) * 1000.0
    completed_at = datetime.now(tz=TIMEZONE)
    response_text = result["response"]
    tokens_input = result.get("tokens_input")
    tokens_output = result.get("tokens_output")

    parse_oid = None
    if request.persist:
        parse_oid = await parse_service.save_analysis(
            job_id=job_id, source=source, model=job.model,
            prompt=request.prompt, consumer_ref=job.consumer_ref,
            tokens_input=tokens_input, tokens_output=tokens_output,
            latency_ms=latency_ms, status="completed",
        )
        metadata = _build_metadata(
            job_id=job_id, source=source, model=job.model,
            prompt=request.prompt, response_text=response_text,
            tokens_input=tokens_input, tokens_output=tokens_output,
            latency_ms=latency_ms, consumer_ref=job.consumer_ref,
            parse_object_id=parse_oid, status="completed",
            started_at=started_at, completed_at=completed_at,
        )
        try:
            await write_job_artifacts(
                job_id, prompt=request.prompt, response=response_text,
                metadata=metadata, context=request.context,
            )
        except Exception as exc:
            logger.warning("Persistencia disco falló %s: %s", job_id, exc)

    llm_job_manager.mark_completed(
        job_id,
        response=response_text,
        tokens_input=tokens_input,
        tokens_output=tokens_output,
        latency_ms=latency_ms,
        parse_object_id=parse_oid,
    )


# ── Streaming SSE ────────────────────────────────────────────────────────────


async def run_stream(
    request: AnalyzeRequest,
    source: str,
    user_id: Optional[str] = None,
) -> AsyncIterator[Tuple[str, Dict[str, Any]]]:
    """
    Generador SSE. Yields tuplas `(event_name, data_dict)`:
        ("token", {"t": "El", "i": 0})
        ("token", {"t": " mapa", "i": 1})
        ...
        ("done",  {"job_id": "...", "tokens_input": N, "tokens_output": M,
                   "latency_ms": ..., "parse_object_id": ...})
    """
    _enforce_input_cap(request.prompt)
    model = _resolve_model(request.params)
    system = _build_system(request.params)
    gen_params = _resolve_params(request.params)
    consumer_ref = (request.context or {}).get("consumer_ref") if request.context else None

    job = llm_job_manager.create(
        source=source,
        model=model,
        prompt_preview=request.prompt[:200],
        consumer_ref=consumer_ref,
    )
    llm_job_manager.mark_running(job.job_id)

    started_at = datetime.now(tz=TIMEZONE)
    t0 = time.perf_counter()
    chunks: list[str] = []
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    i = 0
    error: Optional[str] = None

    try:
        proveedor, provider_usado, model, fb_stream = _abrir_proveedor(request.params, user_id)
        fb_stream = fb_stream or {"fallback": False}

        async def _emitir(prov, prov_name, mdl):
            """
            Bombea el stream de un proveedor. Es un generador propio para poder
            reutilizarlo con el proveedor remoto y, si falla, con el local, sin
            duplicar el manejo de cada frame.
            """
            nonlocal i, tokens_input, tokens_output
            params = _aplicar_perfil_alto(prov_name, mdl, dict(gen_params))
            async for frame in prov.generate_stream(
                model=mdl, prompt=request.prompt, system=system,
                timeout_s=DEFAULT_TIMEOUT_S, **params,
            ):
                t = frame.get("response", "")
                if t:
                    chunks.append(t)
                    yield ("token", {"t": t, "i": i})
                    i += 1
                # Los tokens llegan con NOMBRES y en MOMENTOS distintos según el
                # proveedor, y leer sólo los de Ollama en el frame final dejaba
                # el consumo de todos los remotos en None (kimi/deepseek), con
                # el panel de costos en cero sin que nada avisara:
                #   · Ollama          → frame final (done), prompt_eval_count/eval_count
                #   · OpenAI-compat   → frame INTERMEDIO (done=False), tokens_input/
                #     (kimi, deepseek)  tokens_output, que es donde viaja `usage`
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

        async def _caer_a_local(motivo):
            """
            Reintenta el stream en el modelo local. Se usa tanto ante una
            excepción del remoto como cuando el remoto cierra SIN contenido.
            Sólo es seguro si aún no se emitió ni un token (i == 0): reabrir el
            stream con texto ya en pantalla lo duplicaría.
            """
            nonlocal provider_usado, model, fb_stream
            logger.warning("Fallback a local en streaming: %s (%s)",
                           provider_usado, str(motivo)[:120])
            fb_stream = {
                "fallback": True,
                "fallback_desde": provider_usado,
                "fallback_motivo": str(motivo)[:300],
            }
            provider_usado, model = PROVIDER_LOCAL, LLM_MODEL
            async for ev in _emitir(registry.get_provider_local(),
                                    PROVIDER_LOCAL, LLM_MODEL):
                yield ev

        try:
            async for ev in _emitir(proveedor, provider_usado, model):
                yield ev

            # El stream remoto terminó SIN excepción, pero puede haber cerrado
            # SIN una sola palabra: un modelo de razonamiento (kimi-k3) gasta el
            # presupuesto pensando y cierra limpio con texto vacío. La guarda del
            # proveedor cubre el caso típico, pero esta comprobación no depende de
            # ninguna señal suya — si no salió NADA y no es ya el local, se cae a
            # local igual que ante un fallo. Es la red que faltaba: sin ella, el
            # usuario se quedaba en «Esperando primer token…» y el análisis se
            # guardaba vacío.
            if i == 0 and not LLM_MODEL:
                raise ValueError("El proveedor terminó sin enviar texto.")
            if i == 0 and provider_usado != PROVIDER_LOCAL:
                async for ev in _caer_a_local(
                        "el modelo remoto cerró el stream sin escribir nada "
                        "(razonó sin llegar a responder)"):
                    yield ev
        except Exception as exc:
            # Mismo criterio: sólo se cae a local si no se vio ni un token. Si ya
            # llegó texto, reiniciar mezclaría dos respuestas — mejor un error
            # honesto que un informe corrupto.
            if not LLM_MODEL or i > 0 or provider_usado == PROVIDER_LOCAL:
                raise
            async for ev in _caer_a_local(exc):
                yield ev
    except Exception as exc:
        error = str(exc)
        llm_job_manager.mark_failed(job.job_id, error)
        yield ("error", {"job_id": job.job_id, "error": error})
        return

    latency_ms = (time.perf_counter() - t0) * 1000.0
    completed_at = datetime.now(tz=TIMEZONE)
    response_text = "".join(chunks)

    parse_oid = None
    if request.persist:
        parse_oid = await parse_service.save_analysis(
            job_id=job.job_id, source=source, model=model,
            prompt=request.prompt, consumer_ref=consumer_ref,
            tokens_input=tokens_input, tokens_output=tokens_output,
            latency_ms=latency_ms, status="completed",
        )
        metadata = _build_metadata(
            job_id=job.job_id, source=source, model=model,
            prompt=request.prompt, response_text=response_text,
            tokens_input=tokens_input, tokens_output=tokens_output,
            latency_ms=latency_ms, consumer_ref=consumer_ref,
            parse_object_id=parse_oid, status="completed",
            started_at=started_at, completed_at=completed_at,
        )
        try:
            await write_job_artifacts(
                job.job_id, prompt=request.prompt, response=response_text,
                metadata=metadata, context=request.context,
            )
        except Exception as exc:
            logger.warning("Persistencia stream falló %s: %s", job.job_id, exc)

    llm_job_manager.mark_completed(
        job.job_id,
        response=response_text,
        tokens_input=tokens_input,
        tokens_output=tokens_output,
        latency_ms=latency_ms,
        parse_object_id=parse_oid,
    )

    # Consumo, igual que en run_sync: el proveedor que respondio de verdad.
    await usage_service.registrar(
        user_id=user_id, provider=provider_usado, model=model,
        tokens_input=tokens_input, tokens_output=tokens_output,
        job_id=job.job_id, fallback=bool(fb_stream.get("fallback")),
    )

    yield ("done", {
        "job_id": job.job_id,
        "model": model,
        # `provider` y `fallback*` tambien en streaming: sin ellos, un analisis
        # en streaming no podria decir que lo respondio otro modelo (D4).
        "provider": provider_usado,
        "tokens_input": tokens_input,
        "tokens_output": tokens_output,
        "latency_ms": round(latency_ms, 2),
        "parse_object_id": parse_oid,
        "fallback": bool(fb_stream.get("fallback")),
        "fallback_desde": fb_stream.get("fallback_desde"),
        "fallback_motivo": fb_stream.get("fallback_motivo"),
    })
