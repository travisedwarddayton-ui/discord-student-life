"""One way to talk to the served model.

This module exists because the same defect was found and fixed three separate
times in this service: the model reasons before it answers, that reasoning is
charged against `max_tokens`, and when it runs out the reply arrives as
`finish_reason=length` with a **null content** rather than as an error. Every
caller that did not know this failed differently. The ingest verifier caught it
and disabled itself, reporting a score of -1 that looked like a quirk. The
answer path raised an AttributeError three frames from the cause. The extractor
reported "no relations found" for what was a broken call.

So there is one place that knows about it now.

Two switches are sent, because neither is sufficient alone on this build. The
`/no_think` line is the convention the NYU app's `qwen.py` uses, and its own
comment records that Qwen ignores it for inferential prompts, which it does
here. The chat template flag is what actually works. Both go out together.

Reasoning is off by default. Every use in this service is a mechanical task
against text that is already in the prompt: write a probe question, name the
things in a passage, decide whether a sentence supports a claim, explain a
selected paragraph. None of them are improved by the model thinking about them
first, and all of them are in front of a room waiting on a shared card.
"""
from __future__ import annotations

import json
import re

import httpx

from . import config


class EmptyReply(RuntimeError):
    """The model returned no content. Named, because the cause is almost always
    a budget exhausted by reasoning and the fix is almost never a retry."""


async def complete(prompt: str, *, system: str = "", max_tokens: int = 1200,
                   temperature: float = 0.2, thinking: bool = False,
                   timeout: float = 180.0) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({
        "role": "user",
        "content": prompt if thinking else f"{config.NO_THINK}\n{prompt}",
    })

    payload = {
        "model": config.LLM_MODEL, "messages": messages,
        "temperature": temperature, "max_tokens": max_tokens,
    }
    if not thinking:
        payload["chat_template_kwargs"] = {"enable_thinking": False}

    async with httpx.AsyncClient(timeout=timeout) as client:
        r = await client.post(config.LLM_URL, json=payload)
    if r.status_code != 200:
        raise RuntimeError(f"llm {r.status_code}: {r.text[:200]}")

    choice = r.json()["choices"][0]
    content = choice["message"].get("content")
    if not content:
        raise EmptyReply(
            f"model returned no content (finish_reason={choice.get('finish_reason')}, "
            f"max_tokens={max_tokens})")
    return content


def json_object(text: str) -> dict:
    """Pull the first JSON object out of a reply, tolerating a fenced block or
    a sentence of preamble."""
    fenced = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start:end + 1])


async def yes_no(prompt: str, key: str, *, max_tokens: int = 200) -> bool:
    """A yes or no question. An answer that could not be obtained is a no,
    because every caller here is deciding whether to keep something, and the
    safe direction when the model is unavailable is to drop it."""
    try:
        return bool(json_object(await complete(prompt, max_tokens=max_tokens)).get(key))
    except Exception:
        return False
