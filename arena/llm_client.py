import json
import re
import time
import requests
from django.conf import settings


class ArenaLLMError(Exception):
    pass


def _parse_chat_completion_response(raw_text):
    text = raw_text.strip()
    if not text:
        raise ArenaLLMError("Empty response from LLM endpoint")

    cleaned_no_done = re.sub(r"\s*data:\s*\[DONE\]\s*$", "", text).strip()

    # Pure or multi-line SSE chunked responses ("data: {...}")
    if cleaned_no_done.startswith("data:") or "\ndata:" in cleaned_no_done:
        chunks = []
        for line in cleaned_no_done.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]" or not payload:
                continue
            try:
                obj = json.loads(payload)
            except ValueError:
                continue
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            if delta.get("content"):
                chunks.append(delta["content"])
            elif (choices[0].get("message") or {}).get("content"):
                chunks.append(choices[0]["message"]["content"])
        joined = "".join(chunks).strip()
        if joined:
            return joined
        raise ArenaLLMError("SSE stream contained no content")

    # Standard JSON object or concatenated JSON objects via raw_decode
    decoder = json.JSONDecoder()
    idx = 0
    objs = []
    n = len(cleaned_no_done)
    while idx < n:
        while idx < n and cleaned_no_done[idx].isspace():
            idx += 1
        if idx >= n:
            break
        try:
            obj, next_idx = decoder.raw_decode(cleaned_no_done, idx)
            objs.append(obj)
            idx = next_idx
        except ValueError as exc:
            if objs:
                break
            raise ArenaLLMError(f"Invalid JSON from LLM: {exc}") from exc

    if not objs:
        raise ArenaLLMError(f"No JSON payload in LLM response: {text[:300]}")

    for obj in objs:
        choices = obj.get("choices") or []
        if not choices:
            continue
        msg = choices[0].get("message") or {}
        content = msg.get("content") or msg.get("reasoning_content") or choices[0].get("text") or ""
        if str(content).strip():
            return str(content).strip()

    delta_parts = []
    for obj in objs:
        choices = obj.get("choices") or []
        if choices:
            delta = choices[0].get("delta") or {}
            if delta.get("content"):
                delta_parts.append(delta["content"])
    if delta_parts:
        return "".join(delta_parts).strip()

    raise ArenaLLMError("Empty message content from LLM")


def call_arena_llm(messages, max_tokens=1600, temperature=0.3, timeout=90, retries=1):
    base_url = getattr(settings, "ARENA_LLM_BASE_URL", "https://llm.vcoderlog.com/v1").rstrip("/")
    api_key = getattr(settings, "ARENA_LLM_API_KEY", "")
    model = getattr(settings, "ARENA_LLM_MODEL", "arena")
    if not api_key:
        raise ArenaLLMError("ARENA_LLM_API_KEY is not configured")

    url = f"{base_url}/chat/completions"
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    payload = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    last_err = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code >= 500:
                body = resp.content.decode("utf-8", errors="replace")[:300]
                last_err = ArenaLLMError(f"LLM HTTP {resp.status_code}: {body}")
                if attempt < retries:
                    time.sleep(1.5)
                    continue
                raise last_err
            if resp.status_code >= 400:
                body = resp.content.decode("utf-8", errors="replace")[:400]
                raise ArenaLLMError(f"LLM HTTP {resp.status_code}: {body}")
            raw_text = resp.content.decode("utf-8", errors="replace")
            return _parse_chat_completion_response(raw_text)
        except (requests.RequestException, ArenaLLMError) as exc:
            last_err = exc if isinstance(exc, ArenaLLMError) else ArenaLLMError(f"LLM request failed: {exc}")
            if attempt < retries:
                time.sleep(1.5)
                continue
            raise last_err


def extract_json_block(text):
    cleaned = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", cleaned, re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ArenaLLMError("Could not locate JSON object in LLM output")
    candidate = cleaned[start : end + 1]
    try:
        return json.loads(candidate)
    except ValueError:
        candidate_fixed = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            return json.loads(candidate_fixed)
        except ValueError as exc:
            raise ArenaLLMError(f"Malformed JSON from LLM: {exc}") from exc
