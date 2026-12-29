"""Backend de IA compartido (ollama / claude / deepseek).

aiohttp y anthropic se importan al usarlos: el radar importa este módulo (por AIError) en
cada ciclo y la mayoría de los ciclos no llama a ningún modelo.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from src.logging_config import get_logger
from src.settings import get_settings

if TYPE_CHECKING:
    import anthropic

log = get_logger("ai")

# qwen3 en modo thinking antepone bloques <think>...</think> a la respuesta
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL)

DEEPSEEK_URL = "https://api.deepseek.com/chat/completions"
OLLAMA_TIMEOUT = 180     # s; el radar pide más en modo CPU
DEEPSEEK_TIMEOUT = 120

_claude_client: anthropic.AsyncAnthropic | None = None


class AIError(RuntimeError):
    """Falla del backend de IA: red, timeout, HTTP != 200 o respuesta con forma inesperada.
    Quien llama atrapa esto (y LLMValidationError), no la lista de excepciones de cada cliente."""


def _get_claude() -> anthropic.AsyncAnthropic:
    global _claude_client
    if _claude_client is None:
        import anthropic

        _claude_client = anthropic.AsyncAnthropic()
    return _claude_client


def ollama_payload(model: str, system: str, user_prompt: str, json_mode: bool, max_tokens: int,
                   options: dict | None = None, keep_alive: str | None = None,
                   think: bool | None = None) -> dict:
    """Cuerpo de /api/generate. `options` (num_gpu, num_thread, num_ctx, temperature...) va en
    "options"; `keep_alive` y `think` van arriba.

    num_predict = max_tokens siempre, salvo con el razonamiento activo (think distinto de False,
    p. ej. qwen3 en el bot clásico): ahí los tokens de <think> también cuentan y el tope cortaría
    la respuesta antes del JSON."""
    payload: dict = {"model": model, "system": system, "prompt": user_prompt, "stream": False}
    if json_mode:
        payload["format"] = "json"
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive
    if think is not None:
        payload["think"] = think
    opts = {k: v for k, v in (options or {}).items() if v is not None}
    if think is False and max_tokens:
        opts["num_predict"] = max_tokens
    if opts:
        payload["options"] = opts
    return payload


async def _post_json(url: str, cuerpo: dict, timeout: float, headers: dict | None = None,
                     nombre: str = "IA") -> dict:
    import aiohttp

    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=cuerpo, headers=headers,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status != 200:
                body = (await resp.text())[:200]
                raise AIError(f"{nombre} respondió {resp.status}: {body}")
            data = await resp.json(content_type=None)
    if not isinstance(data, dict):
        raise AIError(f"{nombre} devolvió algo que no es un objeto JSON")
    return data


async def _complete_ollama(system: str, user_prompt: str, json_mode: bool, max_tokens: int,
                           ollama_model: str | None, options: dict | None, keep_alive: str | None,
                           think: bool | None, timeout: float | None) -> str:
    s = get_settings()
    payload = ollama_payload(ollama_model or s.ollama_model, system, user_prompt, json_mode, max_tokens,
                             options, keep_alive, think)
    data = await _post_json(f"{s.ollama_url}/api/generate", payload, timeout or OLLAMA_TIMEOUT, nombre="Ollama")
    texto = data.get("response")
    if not isinstance(texto, str):
        raise AIError("Ollama respondió sin 'response'")
    return _THINK_RE.sub("", texto).strip()


async def _complete_claude(system: str, user_prompt: str, max_tokens: int) -> str:
    import anthropic

    s = get_settings()
    try:
        response = await _get_claude().messages.create(
            model=s.claude_model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user_prompt}],
        )
        return response.content[0].text.strip()
    except anthropic.APIError as e:
        raise AIError(f"Claude: {e}") from e
    except (IndexError, AttributeError) as e:
        raise AIError("Claude devolvió una respuesta con forma inesperada") from e


def deepseek_payload(model: str, system: str, user_prompt: str, max_tokens: int, json_mode: bool) -> dict:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_prompt}],
        "max_tokens": max_tokens,
        "temperature": 0.2,
        "stream": False,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    return payload


def texto_deepseek(data: dict) -> str:
    """choices[0].message.content, o AIError si la respuesta no tiene esa forma."""
    try:
        texto = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as e:
        raise AIError("DeepSeek devolvió una respuesta con forma inesperada") from e
    if not isinstance(texto, str):
        raise AIError("DeepSeek devolvió un contenido vacío")
    return _THINK_RE.sub("", texto).strip()


async def _complete_deepseek(system: str, user_prompt: str, max_tokens: int, json_mode: bool,
                             timeout: float | None) -> str:
    """API compatible con OpenAI. Opcional: solo se usa si hay DEEPSEEK_API_KEY y el radar
    lo habilita (WF_DEEPSEEK=1). Nunca se le manda el nombre ni datos de contacto."""
    s = get_settings()
    if not s.deepseek_api_key:
        raise AIError("DeepSeek no está configurado (falta DEEPSEEK_API_KEY).")
    headers = {"Authorization": f"Bearer {s.deepseek_api_key}", "Content-Type": "application/json"}
    data = await _post_json(DEEPSEEK_URL, deepseek_payload(s.deepseek_model, system, user_prompt, max_tokens,
                                                           json_mode),
                            timeout or DEEPSEEK_TIMEOUT, headers, "DeepSeek")
    return texto_deepseek(data)


async def complete(system: str, user_prompt: str, max_tokens: int = 500, json_mode: bool = False,
                   backend: str | None = None, ollama_model: str | None = None,
                   options: dict | None = None, keep_alive: str | None = None,
                   think: bool | None = None, timeout: float | None = None) -> str:
    """Llamada unificada al backend de IA.

    Por defecto usa el de .env (ollama o claude). El radar pasa `backend`, `ollama_model`,
    `options`, `keep_alive`, `think` y `timeout` según lo que decida el guardián de recursos
    (GPU/CPU/DeepSeek). Las últimas cinco solo las usa Ollama (timeout también DeepSeek).
    Cualquier falla del backend sale como AIError.
    """
    import aiohttp

    backend = backend or get_settings().ai_backend
    log.debug("Llamada IA backend=%s json_mode=%s max_tokens=%s", backend, json_mode, max_tokens)
    try:
        if backend == "ollama":
            return await _complete_ollama(system, user_prompt, json_mode, max_tokens, ollama_model, options,
                                          keep_alive, think, timeout)
        if backend == "deepseek":
            return await _complete_deepseek(system, user_prompt, max_tokens, json_mode, timeout)
        return await _complete_claude(system, user_prompt, max_tokens)
    except AIError:
        raise
    except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as e:
        # red caída, timeout, conexión cortada, JSON roto en la respuesta HTTP
        raise AIError(f"{backend}: {e!r}"[:300]) from e
