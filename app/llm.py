"""Talks to any LLM that offers the OpenAI chat format. The default is Gemini."""
import asyncio
import json
import os

import httpx2

BASE_URL = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai").rstrip("/")
API_KEY = (os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
# Tried in order: if one model is out of quota, the next one answers.
MODELS = [m.strip() for m in os.getenv("LLM_MODELS", "gemini-3.5-flash-lite,gemini-3.1-flash-lite").split(",")]


class LLMError(Exception):
    pass


def tool_schema(tool) -> dict:
    """MCP tool -> OpenAI function. Some LLMs reject "X or null" types, so optional fields become plain X."""
    def simplify(node):
        if isinstance(node, list):
            return [simplify(n) for n in node]
        if not isinstance(node, dict):
            return node
        options = [o for o in node.get("anyOf", []) if o.get("type") != "null"]
        if len(options) == 1:
            node = {**{k: v for k, v in node.items() if k != "anyOf"}, **options[0]}
        return {k: {name: simplify(p) for name, p in v.items()} if k == "properties" else simplify(v)
                for k, v in node.items() if k not in ("title", "default", "additionalProperties", "$schema")}
    return {"type": "function", "function": {"name": tool.name, "description": tool.description,
                                             "parameters": simplify(tool.input_schema)}}


async def stream_chat(messages: list[dict], tools: list[dict]):
    """Yields ("text", piece) while streaming, then ("done", assistant_message, usage)."""
    if not API_KEY:
        raise LLMError("Genie has no LLM key. Set GEMINI_API_KEY on the server.")
    problem = ""
    async with httpx2.AsyncClient(timeout=60) as client:
        for attempt in range(2):
            for model in MODELS:
                body = {"model": model, "messages": messages, "stream": True, "temperature": 0.2,
                        "stream_options": {"include_usage": True}}
                if tools:
                    body["tools"] = tools
                async with client.stream("POST", f"{BASE_URL}/chat/completions", json=body,
                                         headers={"Authorization": f"Bearer {API_KEY}"}) as r:
                    if r.status_code == 200:
                        async for item in _read(r, model):
                            yield item
                        return
                    problem = f"{model} returned {r.status_code}: {(await r.aread()).decode(errors='replace')[:300]}"
                    print("LLM problem:", problem, flush=True)
                    if r.status_code not in (404, 429, 500, 502, 503, 504):
                        raise LLMError("The AI service refused the request. Check the server logs.")
            if attempt == 0:
                await asyncio.sleep(8)  # per-minute limits often clear quickly
    raise LLMError("The AI service is busy or out of quota. Please try again in a minute.")


async def _read(response, model):
    """Join the streamed pieces into one assistant message."""
    text, calls, usage = "", {}, {}
    async for line in response.aiter_lines():
        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
            continue
        chunk = json.loads(line[5:])
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices", []):
            delta = choice.get("delta") or {}
            if delta.get("content"):
                text += delta["content"]
                yield "text", delta["content"]
            for i, piece in enumerate(delta.get("tool_calls") or []):
                key = piece.get("index", i)
                if key in calls and piece.get("id") and piece["id"] != calls[key]["id"]:
                    key = len(calls)  # some servers send every parallel call with index 0
                call = calls.setdefault(key, {"id": piece.get("id") or f"call_{key}", "type": "function",
                                              "function": {"name": "", "arguments": ""}})
                fn = piece.get("function") or {}
                call["function"]["name"] += fn.get("name") or ""
                call["function"]["arguments"] += fn.get("arguments") or ""
                if piece.get("extra_content"):  # Gemini's thought signature must be sent back unchanged
                    call["extra_content"] = piece["extra_content"]
    message = {"role": "assistant", "content": text or None}
    if calls:
        message["tool_calls"] = list(calls.values())
    yield "done", message, {"model": model, "input_tokens": usage.get("prompt_tokens", 0),
                            "output_tokens": usage.get("completion_tokens", 0)}
