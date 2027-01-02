"""OpenAI-compatible HTTP API.

Endpoints
---------
``GET  /health``, ``GET /version``, ``GET /metrics``
``GET  /v1/models``
``POST /v1/completions``          (streaming and non-streaming)
``POST /v1/chat/completions``     (chat template applied server side)
``POST /v1/tokenize``, ``POST /v1/detokenize``
"""

import asyncio
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import mini_vllm
from mini_vllm.config import token_id_upper_bound
from mini_vllm.engine.async_engine import AsyncLLMEngine
from mini_vllm.sampling_params import SamplingParams, check_seed_overflow
from mini_vllm.server.protocol import (
    ChatCompletionRequest,
    ChatMessage,
    CompletionRequest,
    DetokenizeRequest,
    TokenizeRequest,
)

logger = logging.getLogger(__name__)

START_TIME = time.time()


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #


def _sse(payload: dict | str) -> str:
    data = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return f"data: {data}\n\n"


def _normalize_prompts(prompt) -> list:
    if isinstance(prompt, str):
        return [prompt]
    if isinstance(prompt, list):
        if not prompt:
            return []
        if isinstance(prompt[0], int):
            return [prompt]  # a single tokenized prompt
        return list(prompt)
    raise HTTPException(status_code=400, detail="prompt must be a string, token list or a list of them")


def _model_vocab_size(engine) -> int | None:
    """The embedding table's row count, or ``None`` when it cannot be trusted.

    A prompt token id outside ``[0, vocab_size)`` passes the request schema as a
    plain ``int`` and is only detected by ``F.embedding`` on the engine thread,
    where the resulting ``IndexError`` kills the step loop and with it every
    later request.  The bound must therefore be known before the engine sees the
    prompt; an unknown bound fails closed instead of skipping the check.
    """
    try:
        vocab_size = engine.config.vocab_size
    except Exception:  # noqa: BLE001 - any failure means "cannot determine"
        return None
    if isinstance(vocab_size, bool) or not isinstance(vocab_size, int) or vocab_size <= 0:
        return None
    # The table is wider than the tokenizer on real checkpoints (Qwen3-0.6B: 151936
    # rows vs 151669 named tokens), and an id in the gap embeds but decodes to ''.
    try:
        tokenizer = engine.tokenizer
    except Exception:  # noqa: BLE001 - fall back to the table bound
        tokenizer = None
    return token_id_upper_bound(vocab_size, tokenizer)


def _first_invalid_token_id(prompt: list[int], vocab_size: int) -> int | None:
    """The first id in ``prompt`` that the embedding table cannot represent."""
    for token_id in prompt:
        if token_id < 0 or token_id >= vocab_size:
            return token_id
    return None


def _refuse_unreachable_stop_ids(engine, stop_token_ids: list[int] | None) -> None:
    """Reject a ``stop_token_ids`` entry the sampler can never draw.

    ``stop_token_ids`` was the last token-id field on the HTTP surface that was
    not held to the model vocabulary.  The prompt path (:465-471) and
    ``/v1/detokenize`` (:429-443) already answer an out-of-vocabulary id with
    ``400 invalid_request_error``, but a stop id is never embedded: it is
    compared against sampled ids, and the sampler draws only inside
    ``[0, vocab_size)``.  An id outside that range therefore never fires, the
    request runs to ``max_tokens`` and returns ``finish_reason="length"``, and
    from the client's side the stop condition was silently ignored -- the same
    client mistake answered two different ways depending on which field it is in.

    Unlike an unembeddable prompt id, an unchecked stop id cannot kill the step
    loop, so an unknown vocabulary bound (`_model_vocab_size` returns ``None``)
    is not turned into a new 500 here: the check is skipped and the request
    keeps the behaviour it has today.

    Called *after* ``_build_sampling_params`` on purpose.  A runaway list is a
    shape error and ``SamplingParams.__post_init__`` already answers it with
    ``... must contain at most N ids`` (``tests/test_api_server.py:583``); the
    vocabulary bound is a *value* error about the ids that survived that cap,
    so it must not preempt the shape message.
    """
    if not stop_token_ids:
        return
    vocab_size = _model_vocab_size(engine)
    if vocab_size is None:
        return
    bad_id = _first_invalid_token_id(stop_token_ids, vocab_size)
    if bad_id is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"stop token id {bad_id} is outside the model vocabulary "
                f"[0, {vocab_size})"
            ),
        )


def _refuse_unsupported_echo(body) -> None:
    """Refuse ``echo: true`` instead of answering 200 with half a body.

    ``echo`` is declared on :class:`CompletionRequest` so it is no longer
    swallowed as an unknown extra by ``extra="allow"``; it is still not
    implemented.  Re-emitting the prompt is not a one-line change: the prompt
    may be a token-id list and the only decode here drops special tokens (so
    the echoed bytes would differ from the ones the client sent), and a
    streamed ``echo`` would have to seed the first delta of every choice, i.e.
    touch the SSE payload shape.  Until then the honest answer is a typed 400:
    a ``200`` whose ``choices[i].text`` silently omits the prompt makes a
    scoring client score half a body without any way to tell.

    Called as the first statement of the handler, above the ``stream`` branch,
    for the same reason as ``_refuse_fatal_stream``: a check inside the event
    generator can only ever produce a 200.
    """
    if body.echo:
        raise HTTPException(
            status_code=400,
            detail="echo is not supported; the completion text never contains the prompt",
        )


def _refuse_unsupported_suffix(body) -> None:
    """Refuse a non-empty ``suffix`` instead of answering 200 with a continuation.

    ``suffix`` is OpenAI's fill-in-the-middle contract: the returned text is the
    text *inserted between* ``prompt`` and ``suffix``, so the caller assembles
    ``prompt + text + suffix``.  This server generates a plain continuation and
    never conditions on the suffix, so the assembly the caller performs is a
    document whose body was produced without ever seeing the text it is glued
    to -- and nothing in the response says so.  Measured before the fix: a
    request with ``suffix="XX"`` returned a body byte-identical to the same
    request without it.

    Declaring the field on :class:`CompletionRequest` takes it out of the
    unknown-extra set (``extra="allow"`` stays untouched for every other
    parameter); a non-empty value is then refused with the same typed 400 the
    server already uses for input it cannot serve.  ``None`` and ``""`` are
    falsy and keep today's byte-identical 200: an SDK can send an empty suffix
    merely because the parameter was touched.

    Called as the first statement of the handler, above the ``stream`` branch,
    for the same reason as ``_refuse_unsupported_echo``: a check inside the
    event generator can only ever produce a 200.
    """
    if body.suffix:
        raise HTTPException(
            status_code=400,
            detail="suffix is not supported; the completion is a continuation from the prompt, "
                   "not an insertion before suffix",
        )


def _refuse_unsupported_tools(body) -> None:
    """Refuse an OpenAI tool-calling request instead of answering 200 without it.

    ``tools``/``tool_choice``/``parallel_tool_calls`` (and the legacy
    ``functions``/``function_call`` pair, and the message-level ``tool_calls``/
    ``tool_call_id``) are part of the OpenAI chat contract: they change what the
    response *is*.  This server never passes them to
    ``tokenizer.apply_chat_template`` -- it builds ``[{"role": ..., "content":
    ...}]`` only -- so the model answers as if no tool existed.  Measured on the
    real checkpoint before the fix: a request with ``tools`` plus
    ``tool_choice="required"`` returned 200, ``message`` keys exactly
    ``{content, role}`` with no ``tool_calls``, and content character-identical
    to the same request sent without tools; the rendered prompt was 79
    characters instead of 691 and contained neither ``# Tools`` nor the function
    name.  A caller that asked for a hard constraint cannot tell from the
    response that it was dropped.

    Message-level state is worse than merely dropped: ``ChatMessage.text``
    flattens an assistant turn that carried ``tool_calls`` to ``""``, so the
    ``<tool_call>...</tool_call>`` block vanishes while the following
    ``<tool_response>`` stays -- a dangling tool response after an empty
    assistant turn.

    So the fields are declared on the schema (taking them out of the
    unknown-extra set; ``extra="allow"`` stays untouched for every other
    parameter) and a request that actually asks for tools gets the same typed
    400 the server already uses for input it cannot serve.  No-op attachments
    -- ``tools: []``/``null``, ``tool_choice`` ``null``/``"none"``/``"auto"``,
    ``parallel_tool_calls: false`` -- are falsy or the OpenAI default and keep
    today's byte-identical 200.

    Called as the first statement of the handler: a check after the template
    work would be indistinguishable from success for a client that only reads
    the status line.
    """
    wants_tools = bool(body.tools) or bool(body.functions)
    choice = body.tool_choice
    if isinstance(choice, dict) or (isinstance(choice, str) and choice not in ("none", "auto")):
        wants_tools = True
    if body.parallel_tool_calls:
        wants_tools = True
    if body.function_call not in (None, "none", "auto"):
        wants_tools = True
    if any(message.tool_calls or message.tool_call_id for message in body.messages):
        wants_tools = True
    if wants_tools:
        raise HTTPException(
            status_code=400,
            detail="the tool-calling contract is not supported: tools/tool_choice/tool_calls are "
                   "never passed to the chat template, so the model would answer without them",
        )


def _refuse_unsupported_logit_bias(body) -> None:
    """Refuse a non-empty ``logit_bias`` instead of answering 200 without it.

    ``logit_bias`` is not a quality knob: it is a hard constraint on the next
    token's distribution (a ``-100`` entry is a veto, a ``+100`` entry a hard
    preference).  This server has no logits processor at all -- the field is
    absent from ``_build_sampling_params`` and the string does not appear
    anywhere else in ``mini_vllm`` -- so a bias is absorbed by
    ``extra="allow"`` and dropped.  Measured on the tiny fixture before the
    fix: banning the token the model actually emits (``{"62": -100.0}``) still
    returned that token as ``choices[0].text``, with the body byte-identical
    to the same request sent without a bias and ``finish_reason="length"``, so
    the caller cannot even infer that its veto was skipped.  An
    out-of-vocabulary or negative id behaves the same way, while the *same*
    client mistake in ``stop_token_ids`` is already a typed 400
    (``_refuse_unreachable_stop_ids``), which is the precedent this follows.

    Declaring the field on the request models takes it out of the
    unknown-extra set (``extra="allow"`` stays untouched for every other
    parameter); ``None`` and ``{}`` are falsy and keep today's byte-identical
    200, because an SDK can send an empty map merely because the parameter was
    touched.  Called above the ``stream`` branch: a check inside the event
    generator can only ever produce a 200.
    """
    if body.logit_bias:
        raise HTTPException(
            status_code=400,
            detail="logit_bias is not supported: this server has no logits processor, so the "
                   "completion is generated unconstrained and a biased-away token can still be returned",
        )


def _refuse_unsupported_logprobs(body, *, zero_is_request: bool) -> None:
    """Refuse ``logprobs``/``top_logprobs`` instead of answering 200 with null.

    ``logprobs`` is not decoration: it changes what the response *is*.  A client
    that asks for it reads ``choices[i].logprobs`` as the per-token distribution
    it intends to score, rerank, or filter with.  This server has no logits
    exposure at all -- every choice carries a hard-coded ``"logprobs": None``
    (the non-streaming path at :718 and the SSE delta at :784) -- so the field is
    absorbed by ``extra="allow"`` and the caller gets a 200 whose body silently
    reports "no probabilities available" for the very tokens it was told would
    have them.

    Declaring the fields on the request models takes them out of the
    unknown-extra set (``extra="allow"`` stays untouched for every other
    parameter) and a request that actually asks for them gets the same typed 400
    the server already uses for ``echo``, ``suffix``, ``tools`` and
    ``logit_bias``.  The guard is deliberately asymmetric, because the two
    endpoints' defaults are not the same contract:

    * completions -- ``logprobs: 0`` is OpenAI's "return the chosen token's own
      logprob", i.e. it *is* a request, so the guard is ``is not None``;
    * chat -- ``logprobs: false`` is the documented default and an SDK may send
      it merely because the parameter was touched, so the guard is truthiness.

    ``None``/``False`` keep today's byte-identical 200.  Called above the
    ``stream`` branch for the same reason as ``_refuse_fatal_stream``: a check
    inside the event generator can only ever produce a 200.
    """
    requested = body.logprobs is not None if zero_is_request else bool(body.logprobs)
    if requested or bool(getattr(body, "top_logprobs", None)):
        raise HTTPException(
            status_code=400,
            detail="logprobs/top_logprobs are not supported: this server never exposes the "
                   "next-token distribution, so every choice carries logprobs=null",
        )


def _refuse_unsupported_response_format(body) -> None:
    """Refuse ``response_format`` instead of answering 200 with plain prose.

    ``response_format`` is a *shape* request, not a knob: ``{"type":
    "json_object"}`` tells the client that ``choices[i].message.content`` can be
    handed straight to ``json.loads``, and a caller that sends it is usually
    wiring a parser, not reading the text.  This server has no grammar, schema
    or guided-decoding sampler -- ``response_format`` appeared nowhere in
    ``mini_vllm`` -- so ``extra="allow"`` absorbed it and dropped it, and the
    answer was a 200 carrying whatever free text the model produced.

    Same shape as ``echo``, ``suffix``, ``tools``, ``logit_bias`` and
    ``logprobs``: the caller asked for something the server cannot produce, and
    the 200 said nothing about it.  The honest discount, recorded because it is
    real: unlike ``logprobs``, this lie is *detectable* client-side -- the first
    ``json.loads`` raises -- so the 400 is a clarity fix, not a fix for silent
    corruption.  ``None`` keeps today's byte-identical 200, and the field is
    only on the chat model because ``/v1/completions`` has no JSON mode in the
    OpenAI schema.
    """
    if body.response_format is not None:
        raise HTTPException(
            status_code=400,
            detail="response_format is not supported: this server has no grammar, schema or "
                   "guided-decoding sampler, so the completion is unconstrained text whatever "
                   "the request asks for",
        )


def _unauthorized(detail: str = "invalid or missing API key") -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"error": {"message": detail, "type": "invalid_request_error", "code": "invalid_api_key"}},
        headers={"WWW-Authenticate": "Bearer"},
    )


def _refuse_fatal_stream(engine) -> None:
    """Refuse a fatal engine BEFORE the stream's status line is committed.

    ``StreamingResponse`` sends its status line and headers before the first
    body byte, so a check inside the event generator can only ever produce a
    200 -- an empty-looking success for a request that will never be served.
    Raising here, in the handler, keeps a fatal engine on the same code path as
    the non-streaming refusal (``unhandled_error_handler`` below): one
    ``server_error`` body whether the client asked for a stream or not.
    """
    if engine.is_fatal():
        raise RuntimeError(f"engine is in a fatal state: {engine.fatal_error}")


#: Routes that stay reachable without a credential while ``--api-key`` is set.
#: ``/health`` must, because the probe that decides whether to restart the
#: process cannot carry a bearer token.  Everything else -- including the
#: framework's own ``/docs``, ``/redoc`` and ``/openapi.json`` -- is gated:
#: a *guard* that only covers the ``/v1`` prefix is not a guard, it is a
#: convention, and ``/metrics`` and ``/version`` leak the model name, the
#: build and the traffic pattern to an anonymous caller.
PUBLIC_PATHS = frozenset({"/health"})


def _authorize(request: Request, api_key: str | None) -> bool:
    """Return True when the request may proceed."""
    if not api_key:
        return True
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return False
    return header.split(" ", 1)[1].strip() == api_key


def _apply_chat_template(
    tokenizer,
    messages: list[ChatMessage],
    template_kwargs: dict[str, Any] | None = None,
) -> str:
    dicts = [{"role": m.role, "content": m.text()} for m in messages]
    kwargs = dict(template_kwargs or {})

    def transcript_or_raise(error: BaseException) -> str:
        # The plain transcript is the documented behaviour for tokenizers that
        # have no chat template.  It is NOT a fallback for a template that
        # raises: that used to answer 200 with a ``role: content`` prompt (no
        # BOS/EOS, no generation marker) the caller never asked for, and the
        # only symptom was a worse completion under a normal finish_reason.
        if getattr(tokenizer, "chat_template", None) is not None:
            raise error
        transcript = "".join(f"{m['role']}: {m['content']}\n" for m in dicts)
        return transcript + "assistant: "

    try:
        return tokenizer.apply_chat_template(
            dicts, tokenize=False, add_generation_prompt=True, **kwargs
        )
    except TypeError as error:
        # Older templates reject unknown kwargs (e.g. enable_thinking); retry
        # plain.  A TypeError with nothing to retry is the template failing.
        if not kwargs:
            return transcript_or_raise(error)
        try:
            return tokenizer.apply_chat_template(
                dicts, tokenize=False, add_generation_prompt=True
            )
        except Exception as retry_error:
            return transcript_or_raise(retry_error)
    except Exception as error:
        return transcript_or_raise(error)


def _build_sampling_params(
    body,
    default_max_tokens: int,
    stop: str | list[str] | None,
    stop_token_ids: list[int] | None,
) -> SamplingParams:
    raw_max_tokens = (
        body.effective_max_tokens if isinstance(body, ChatCompletionRequest) else body.max_tokens
    )
    check_seed_overflow(body.seed, body.n)
    return SamplingParams(
        temperature=body.temperature,
        max_tokens=raw_max_tokens or default_max_tokens,
        min_tokens=body.min_tokens,
        top_k=body.top_k,
        top_p=body.top_p,
        repetition_penalty=body.repetition_penalty,
        seed=body.seed,
        ignore_eos=body.ignore_eos,
        stop=stop,
        stop_token_ids=stop_token_ids or [],
        skip_special_tokens=body.skip_special_tokens,
    )


def _candidate_params(params: SamplingParams, j: int) -> SamplingParams:
    """Candidate j of an ``n``-candidate request.

    All candidates share one ``SamplingParams`` object; without a per-candidate
    copy every sequence would carry the same seed and the ``n`` draws would
    collapse into ``n`` copies of candidate 0.  ``seed + j`` keeps candidates
    mutually distinct while remaining replayable.
    """
    if params.seed is None or j == 0:
        return params
    return replace(params, seed=params.seed + j)


async def _collect(agen):
    """Drain one ``engine.generate`` iteration and return its final output."""
    last = None
    async for output in agen:
        last = output
    if last is None:  # pragma: no cover - defensive
        raise HTTPException(status_code=500, detail="engine produced no output")
    return last


async def _collect_all(engine: AsyncLLMEngine, jobs):
    """Return the final :class:`RequestOutput` of every ``(prompt, params, id)`` job.

    ``asyncio.gather`` propagates the first exception but leaves the other
    awaitables running, so a bare ``gather`` over :func:`_collect` would let the
    surviving candidates decode on after the caller already has an error.
    :meth:`AsyncLLMEngine.generate` only queues its abort when the generator is
    closed while unfinished (``async_engine.generate``'s ``finally``), and a
    generator that exhausts normally looks finished, so the abandoned sequences
    would never be aborted.  The generators are therefore created here, in job
    order, and closed on the first failure.  The order is not negotiable:
    cancel the drain tasks, *await* them, and only then ``aclose()`` -- closing
    a generator that a live task is still iterating raises
    ``RuntimeError('aclose(): asynchronous generator is already running')``.
    The original exception object is re-raised unchanged.
    """
    generators = [
        engine.generate(prompt, params, request_id) for prompt, params, request_id in jobs
    ]
    tasks = [asyncio.create_task(_collect(agen)) for agen in generators]
    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise
    finally:
        for agen in generators:
            await agen.aclose()


def _usage_dict(usage) -> dict:
    return {
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "total_tokens": usage.total_tokens,
    }


# --------------------------------------------------------------------------- #
# App factory
# --------------------------------------------------------------------------- #


def create_app(
    engine: AsyncLLMEngine,
    tokenizer,
    served_model_name: str,
    api_key: str | None = None,
    default_max_tokens: int = 256,
    shutdown_engine: bool = True,
) -> FastAPI:
    max_model_len = int(engine.config.max_model_len)

    # The key is an admission decision, not a default.  ``_authorize`` opens
    # with ``if not api_key: return True``, so a falsy key -- most often an
    # unset ``$MINI_VLLM_API_KEY`` that expanded to "" -- silently serves every
    # ``/v1`` route unauthenticated instead of refusing to start.  The same
    # function trims the client credential before comparing, so a padded key
    # can never match any client: the server would 401 every request forever.
    # Refuse both here, where the operator still sees the reason.
    if api_key is not None:
        if not api_key.strip():
            raise ValueError(
                "api_key must be a non-empty string; pass None to disable authentication"
            )
        if api_key != api_key.strip():
            raise ValueError(
                "api_key must not have leading or trailing whitespace: the client "
                "credential is trimmed before comparison, so a padded key could "
                "never authenticate any request"
            )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("mini-vllm API server ready (model=%s, max_model_len=%d)", served_model_name, max_model_len)
        try:
            yield
        finally:
            if shutdown_engine:
                await engine.shutdown()

    app = FastAPI(
        title="mini-vllm",
        version=mini_vllm.__version__,
        description="A minimal vLLM-style engine with an OpenAI-compatible API",
        lifespan=lifespan,
    )
    app.state.engine = engine
    app.state.tokenizer = tokenizer

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        start = time.perf_counter()
        if request.url.path not in PUBLIC_PATHS and not _authorize(request, api_key):
            response = _unauthorized()
        else:
            response = await call_next(request)
        location = response.headers.get("location")
        if location:
            # Starlette's trailing-slash 307 is built from the client's own Host
            # header (starlette/routing.py: URL(scope=redirect_scope)), so an
            # attacker-chosen Host is echoed back as an absolute URL.  Emit a
            # path-only reference instead: RFC 7231 sec 7.1.2 allows it and every
            # HTTP client resolves it against the request URL, so the 307 keeps
            # working for missing-slash clients.
            parts = urlsplit(location)
            if parts.scheme in ("http", "https") and parts.netloc == request.url.netloc:
                response.headers["location"] = urlunsplit(
                    ("", "", parts.path, parts.query, parts.fragment)
                )
        elapsed = (time.perf_counter() - start) * 1000
        if request.url.path not in PUBLIC_PATHS:
            logger.info("%s %s -> %d (%.1f ms)", request.method, request.url.path, response.status_code, elapsed)
        return response

    # ---------------------------------------------------------------- metadata
    @app.get("/")
    async def root():
        return {
            "message": "mini-vllm API server",
            "version": mini_vllm.__version__,
            "model": served_model_name,
            "docs": "/docs",
            "endpoints": ["/v1/completions", "/v1/chat/completions", "/v1/models", "/health", "/metrics"],
        }

    @app.get("/health")
    async def health():
        uptime = round(time.time() - START_TIME, 1)
        if engine.is_fatal():
            return JSONResponse(
                status_code=503,
                content={"status": "error", "uptime": uptime, "detail": str(engine.fatal_error)},
            )
        return {"status": "ok", "uptime": uptime}

    @app.get("/version")
    async def version():
        return {"version": mini_vllm.__version__, "model": served_model_name}

    @app.get("/v1/models")
    async def list_models():
        return {
            "object": "list",
            "data": [
                {
                    "id": served_model_name,
                    "object": "model",
                    "created": int(START_TIME),
                    "owned_by": "mini-vllm",
                    "root": engine.model_path,
                    "max_model_len": max_model_len,
                }
            ],
        }

    @app.get("/v1/models/{model_id}")
    async def get_model(model_id: str):
        if model_id not in (served_model_name, engine.model_path, "default"):
            raise HTTPException(status_code=404, detail=f"model {model_id!r} not found")
        return {
            "id": served_model_name,
            "object": "model",
            "created": int(START_TIME),
            "owned_by": "mini-vllm",
            "root": engine.model_path,
            "max_model_len": max_model_len,
        }

    @app.get("/metrics")
    async def metrics():
        stats = engine.stats()
        lines = [
            "# HELP mini_vllm_requests_total Requests admitted since start",
            "# TYPE mini_vllm_requests_total counter",
            f"mini_vllm_requests_total {stats.get('requests', 0)}",
            "# HELP mini_vllm_prompt_tokens_total Prompt tokens processed",
            "# TYPE mini_vllm_prompt_tokens_total counter",
            f"mini_vllm_prompt_tokens_total {stats.get('prompt_tokens', 0)}",
            "# HELP mini_vllm_generation_tokens_total Generated tokens",
            "# TYPE mini_vllm_generation_tokens_total counter",
            f"mini_vllm_generation_tokens_total {stats.get('generation_tokens', 0)}",
            "# HELP mini_vllm_running_requests Sequences in the decode loop",
            "# TYPE mini_vllm_running_requests gauge",
            f"mini_vllm_running_requests {stats.get('running', 0)}",
            "# HELP mini_vllm_waiting_requests Sequences waiting for admission",
            "# TYPE mini_vllm_waiting_requests gauge",
            f"mini_vllm_waiting_requests {stats.get('waiting', 0)}",
            "# HELP mini_vllm_kv_cache_usage_ratio Fraction of KV blocks in use",
            "# TYPE mini_vllm_kv_cache_usage_ratio gauge",
            f"mini_vllm_kv_cache_usage_ratio {stats.get('kv_cache_usage', 0.0)}",
        ]
        return PlainTextResponse("\n".join(lines) + "\n")

    # -------------------------------------------------------------- tokenizers
    @app.post("/v1/tokenize")
    async def tokenize(body: TokenizeRequest):
        batch = not isinstance(body.prompt, str)
        prompts = list(body.prompt) if batch else [body.prompt]
        encoded = [tokenizer.encode(p, add_special_tokens=body.add_special_tokens) for p in prompts]
        # The response shape follows the request shape, not the prompt count: a
        # one-element batch must stay a batch, otherwise it is indistinguishable
        # from the single-string form and a client iterating `tokens` gets ints.
        tokens = encoded if batch else encoded[0]
        count = sum(len(ids) for ids in encoded)
        return {"count": count, "max_model_len": max_model_len, "tokens": tokens}

    @app.post("/v1/detokenize")
    async def detokenize(body: DetokenizeRequest):
        # ``tokenizer.decode`` is not a validator: a negative or >2**32 id
        # raises a bare ``OverflowError`` from the C tokenizer, and an id in the
        # table/tokenizer gap silently decodes to ''.  Both are client mistakes,
        # so apply the same vocabulary bound the prompt path already enforces
        # instead of letting the first one surface as an untyped 500.
        if body.tokens:
            vocab_size = _model_vocab_size(engine)
            if vocab_size is None:
                return error_response(
                    500,
                    "cannot validate token ids: the model vocabulary size is unavailable",
                    type_="server_error",
                )
            bad_id = _first_invalid_token_id(body.tokens, vocab_size)
            if bad_id is not None:
                raise HTTPException(
                    status_code=400,
                    detail=f"token id {bad_id} is outside the model vocabulary [0, {vocab_size})",
                )
        return {"text": tokenizer.decode(body.tokens, skip_special_tokens=body.skip_special_tokens)}

    # -------------------------------------------------------------- completions
    @app.post("/v1/completions")
    async def create_completion(body: CompletionRequest):
        _refuse_unsupported_echo(body)
        _refuse_unsupported_suffix(body)
        _refuse_unsupported_logit_bias(body)
        _refuse_unsupported_logprobs(body, zero_is_request=True)
        prompts = _normalize_prompts(body.prompt)
        if not prompts:
            raise HTTPException(status_code=400, detail="prompt must not be empty")
        token_prompts = [prompt for prompt in prompts if isinstance(prompt, list)]
        vocab_size = _model_vocab_size(engine) if token_prompts else None
        if token_prompts and vocab_size is None:
            # Without the vocabulary bound the ids cannot be checked, and one
            # unchecked id is fatal to the whole engine; refuse the request.
            return error_response(
                500,
                "cannot validate prompt token ids: the model vocabulary size is unavailable",
                type_="server_error",
            )
        for prompt in prompts:
            if isinstance(prompt, list):
                bad_id = _first_invalid_token_id(prompt, vocab_size)
                if bad_id is not None:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"prompt token id {bad_id} is outside the model vocabulary "
                            f"[0, {vocab_size})"
                        ),
                    )
            length = len(prompt) if isinstance(prompt, list) else len(tokenizer.encode(prompt))
            # A zero-token prompt can only fail later, inside the engine, after
            # StreamingResponse has already sent a 200 status line.  Refuse it
            # here instead, with the engine's own message, so both transports
            # answer identically.
            if length == 0:
                raise HTTPException(
                    status_code=400,
                    detail="prompt must contain at least one token",
                )
            if length >= max_model_len:
                raise HTTPException(
                    status_code=400,
                    detail=f"prompt has {length} tokens, max_model_len is {max_model_len}",
                )

        params = _build_sampling_params(body, default_max_tokens, body.stop, body.stop_token_ids)
        _refuse_unreachable_stop_ids(engine, body.stop_token_ids)
        request_id = f"cmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        model_name = body.model or served_model_name
        include_usage = bool((body.stream_options or {}).get("include_usage"))
        # `n` candidates per prompt; the choice index is prompt_index * n + candidate.
        jobs = [
            (i * body.n + j, prompt, f"{request_id}-{i}-{j}", _candidate_params(params, j))
            for i, prompt in enumerate(prompts)
            for j in range(body.n)
        ]

        if body.stream:
            _refuse_fatal_stream(engine)
            return StreamingResponse(
                _stream_completions(
                    engine, jobs, request_id, model_name, created, include_usage, body.n
                ),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        results = await _collect_all(
            engine, [(prompt, p, rid) for _, prompt, rid, p in jobs]
        )
        choices = []
        prompt_tokens = completion_tokens = 0
        for (index, _, _, _), result in zip(jobs, results):
            completion = result.outputs[0]
            choices.append(
                {
                    "text": completion.text,
                    "index": index,
                    "logprobs": None,
                    "finish_reason": completion.finish_reason,
                }
            )
            completion_tokens += result.usage.completion_tokens
            if index % body.n == 0:  # the prompt is only counted once per prompt
                prompt_tokens += result.usage.prompt_tokens
        return {
            "id": request_id,
            "object": "text_completion",
            "created": created,
            "model": model_name,
            "choices": choices,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }

    async def _stream_completions(
        engine, jobs, request_id, model_name, created, include_usage, n
    ):
        queue: asyncio.Queue = asyncio.Queue()
        # Per-choice usage, aggregated once at the end: OpenAI streams a single
        # extra chunk (before [DONE]) whose usage covers the whole request, so
        # the prompt is billed once per prompt no matter how many choices ran.
        usages: dict[int, object] = {}

        async def worker(index: int, prompt, rid: str, p: SamplingParams):
            try:
                async for output in engine.generate(prompt, p, rid):
                    await queue.put((index, output))
            except BaseException as exc:  # noqa: BLE001 - surfaced to the client
                await queue.put((index, exc))
            finally:
                await queue.put((index, None))

        tasks = [asyncio.create_task(worker(*job)) for job in jobs]
        pending = len(tasks)
        try:
            while pending:
                index, output = await queue.get()
                if output is None:
                    pending -= 1
                    continue
                if isinstance(output, BaseException):
                    yield _sse({"error": {"message": str(output), "type": "engine_error"}})
                    if engine.is_fatal():
                        # The sequence can never finish: stop here so the client
                        # gets one error frame and NO success terminator.  A
                        # per-request error on a live engine (140620's rejected
                        # prompt) must keep streaming its siblings to [DONE].
                        return
                    continue
                completion = output.outputs[0]
                delta = completion.delta
                finish_reason = completion.finish_reason if output.finished else None
                if not delta and finish_reason is None:
                    continue
                payload = {
                    "id": request_id,
                    "object": "text_completion",
                    "created": created,
                    "model": model_name,
                    "choices": [
                        {"text": delta, "index": index, "logprobs": None, "finish_reason": finish_reason}
                    ],
                }
                if include_usage:
                    # OpenAI: with include_usage every chunk has a usage field,
                    # null except on the single trailing whole-request chunk.
                    payload["usage"] = None
                yield _sse(payload)
                if output.finished and include_usage:
                    usages[index] = output.usage
        finally:
            for task in tasks:
                task.cancel()
        if include_usage and usages:
            prompt_tokens = sum(
                usage.prompt_tokens for index, usage in usages.items() if index % n == 0
            )
            completion_tokens = sum(usage.completion_tokens for usage in usages.values())
            yield _sse(
                {
                    "id": request_id,
                    "object": "text_completion",
                    "created": created,
                    "model": model_name,
                    "choices": [],
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                    },
                }
            )
        yield _sse("[DONE]")

    # ----------------------------------------------------------- chat interface
    @app.post("/v1/chat/completions")
    async def create_chat_completion(body: ChatCompletionRequest):
        _refuse_unsupported_tools(body)
        _refuse_unsupported_logit_bias(body)
        _refuse_unsupported_logprobs(body, zero_is_request=False)
        _refuse_unsupported_response_format(body)
        if not body.messages:
            raise HTTPException(status_code=400, detail="messages must not be empty")

        prompt_text = _apply_chat_template(
            tokenizer, body.messages, body.chat_template_kwargs
        )
        prompt_ids = tokenizer.encode(prompt_text, add_special_tokens=False)
        if not prompt_ids:
            raise HTTPException(status_code=400, detail="the chat template produced an empty prompt")
        if len(prompt_ids) >= max_model_len:
            raise HTTPException(
                status_code=400,
                detail=f"prompt has {len(prompt_ids)} tokens, max_model_len is {max_model_len}",
            )

        params = _build_sampling_params(
            body,
            default_max_tokens,
            body.stop,
            body.stop_token_ids,
        )
        _refuse_unreachable_stop_ids(engine, body.stop_token_ids)
        request_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        model_name = body.model or served_model_name
        include_usage = bool((body.stream_options or {}).get("include_usage"))

        if body.stream:
            _refuse_fatal_stream(engine)
            return StreamingResponse(
                _stream_chat(engine, prompt_ids, body.n, params, request_id, model_name, created, include_usage),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        results = await _collect_all(
            engine,
            [
                (prompt_ids, _candidate_params(params, j), f"{request_id}-{j}")
                for j in range(body.n)
            ],
        )
        choices = []
        completion_tokens = 0
        for index, output in enumerate(results):
            completion = output.outputs[0]
            choices.append(
                {
                    "index": index,
                    "message": {"role": "assistant", "content": completion.text},
                    "finish_reason": completion.finish_reason,
                }
            )
            completion_tokens += output.usage.completion_tokens
        prompt_tokens = results[0].usage.prompt_tokens
        return {
            "id": request_id,
            "object": "chat.completion",
            "created": created,
            "model": model_name,
            "choices": choices,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": prompt_tokens + completion_tokens,
            },
        }

    async def _stream_chat(engine, prompt_ids, n, params, request_id, model_name, created, include_usage):
        def chunk(index: int, delta: dict, finish_reason: str | None = None, usage: dict | None = None):
            payload = {
                "id": request_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model_name,
                "choices": [{"index": index, "delta": delta, "finish_reason": finish_reason}],
            }
            if usage is not None:
                payload["usage"] = usage
            elif include_usage:
                # OpenAI: with include_usage every chunk has a usage field,
                # null except on the single trailing whole-request chunk.
                payload["usage"] = None
            return _sse(payload)

        yield chunk(0, {"role": "assistant", "content": ""})
        queue: asyncio.Queue = asyncio.Queue()
        usages: dict[int, object] = {}

        async def worker(index: int):
            try:
                async for output in engine.generate(
                    prompt_ids, _candidate_params(params, index), f"{request_id}-{index}"
                ):
                    await queue.put((index, output))
            except BaseException as exc:  # noqa: BLE001 - surfaced to the client
                await queue.put((index, exc))
            finally:
                await queue.put((index, None))

        tasks = [asyncio.create_task(worker(index)) for index in range(n)]
        pending = len(tasks)
        try:
            while pending:
                index, output = await queue.get()
                if output is None:
                    pending -= 1
                    continue
                if isinstance(output, BaseException):
                    yield _sse({"error": {"message": str(output), "type": "engine_error"}})
                    if engine.is_fatal():
                        # Same rule as the completions sibling: a dead engine is
                        # terminal, a rejected request on a live engine is not.
                        return
                    continue
                completion = output.outputs[0]
                if not output.finished:
                    if completion.delta:
                        yield chunk(index, {"content": completion.delta})
                    continue
                if completion.delta:
                    yield chunk(index, {"content": completion.delta})
                yield chunk(index, {}, completion.finish_reason)
                if include_usage:
                    usages[index] = output.usage
        finally:
            for task in tasks:
                task.cancel()
        if include_usage and usages:
            # OpenAI/vLLM shape: one extra chunk right before [DONE], with
            # ``choices == []`` and usage for the whole request (the prompt is
            # billed once, not once per choice).
            prompt_tokens = usages[min(usages)].prompt_tokens
            completion_tokens = sum(usage.completion_tokens for usage in usages.values())
            yield _sse(
                {
                    "id": request_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model_name,
                    "choices": [],
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                    },
                }
            )
        yield _sse("[DONE]")

    # ------------------------------------------------------------------- errors
    # OpenAI clients expect `{"error": {...}}` bodies, so every 4xx is shaped alike.
    def error_response(
        status_code: int,
        message: str,
        code: str | None = None,
        type_: str = "invalid_request_error",
        headers: dict[str, str] | None = None,
    ) -> JSONResponse:
        error = {"message": message, "type": type_}
        if code:
            error["code"] = code
        return JSONResponse(status_code=status_code, content={"error": error}, headers=headers)

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        return error_response(400, str(exc))

    # Starlette's router raises ``starlette.exceptions.HTTPException`` -- the
    # base of the FastAPI subclass -- for a 404 (no route matched) and a 405
    # (path matched, method did not), so the handler must be registered on the
    # base class or those responses fall through to FastAPI's default
    # ``{"detail": ...}`` body.  ``exc.headers`` carries the 405 ``Allow`` list
    # (and any future ``WWW-Authenticate``); dropping it would be a regression.
    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        return error_response(exc.status_code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        # A dead engine is not the client's fault, so it must not be reported as
        # invalid_request_error: OpenAI clients branch on `error.type`, and a
        # fatal RuntimeError used to leave Starlette's plain-text 500 with no
        # error object at all. Streaming already emits a typed engine_error.
        logger.exception("unhandled error serving %s %s", request.method, request.url.path)
        return error_response(500, "internal server error", type_="server_error")

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        location = ".".join(str(part) for part in first.get("loc", ()) if part != "body")
        message = first.get("msg", "invalid request")
        return error_response(400, f"{location}: {message}" if location else message)

    return app
