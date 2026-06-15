from __future__ import annotations

import tiktoken

_ENC_CACHE: dict[str, tiktoken.Encoding] = {}


def _enc() -> tiktoken.Encoding:
    if "cl100k_base" not in _ENC_CACHE:
        _ENC_CACHE["cl100k_base"] = tiktoken.get_encoding("cl100k_base")
    return _ENC_CACHE["cl100k_base"]


def count_text_tokens(text: str) -> int:
    if not text:
        return 0
    try:
        return len(_enc().encode(text))
    except Exception:
        # rough fallback: ~4 chars per token
        return max(1, len(text) // 4)


def count_messages_tokens(messages: list[dict]) -> int:
    total = 0
    for m in messages:
        content = m.get("content") or ""
        if isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and "text" in part:
                    total += count_text_tokens(part["text"])
        else:
            total += count_text_tokens(content)
        total += 4  # role/format overhead per message (OpenAI's rough heuristic)
    return total
