"""Thin layer over the OpenAI Responses API."""
import json
import logging
from functools import lru_cache

import openai

from .. import i18n
from ..config import settings
from ..i18n import tr

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _client() -> openai.OpenAI:
    if not settings.openai_key:
        raise LLMError(tr("OPENAI_API_KEY is not set"))
    return openai.OpenAI(api_key=settings.openai_key, timeout=180, max_retries=2)


def _call(instructions: str, data, fast: bool, **extra) -> str:
    body = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, default=str)
    try:
        # store=False: requests are not added to the stored responses on OpenAI's side
        resp = _client().responses.create(model=settings.fast_model if fast else settings.model,
                                          instructions=f"{instructions}\nWrite all prose in {i18n.language()}.", input=body, store=False, **extra)
    except openai.AuthenticationError as exc:
        raise LLMError(tr("The OpenAI key is invalid. Check OPENAI_API_KEY in .env.")) from exc
    except openai.OpenAIError as exc:
        log.warning("openai error: %s", type(exc).__name__)
        raise LLMError(tr("OpenAI request failed: {error}", error=type(exc).__name__)) from exc
    if resp.status != "completed" or not resp.output_text:
        raise LLMError(tr("The OpenAI response was incomplete or refused"))
    return resp.output_text


def text(instructions: str, data, fast: bool = False) -> str:
    return _call(instructions, data, fast)


def structured(instructions: str, data, name: str, schema: dict, fast: bool = False) -> dict:
    out = _call(instructions, data, fast, text={"format": {"type": "json_schema", "name": name, "schema": schema, "strict": True}})
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise LLMError(tr("OpenAI returned invalid JSON")) from exc
