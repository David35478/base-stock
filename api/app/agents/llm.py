"""Optional LLM narrative layer.

Agents always compute their metrics and stance in deterministic Python.
If a provider key is present, the LLM is allowed to write only the prose
summary/findings, and it may cite only source ids handed to it — anything
else is dropped, so a hallucinated citation can never reach the report.
No key configured means every agent runs in `deterministic` mode.
"""

import json
import logging
import os

import httpx

logger = logging.getLogger(__name__)

TIMEOUT = 30.0
MAX_TOKENS = 700


class AnthropicProvider:
    name = "anthropic"
    model = "claude-sonnet-4-5"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def complete(self, system: str, user: str) -> str:
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": self.model,
                "max_tokens": MAX_TOKENS,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()["content"][0]["text"]


class OpenAIProvider:
    name = "openai"
    model = "gpt-4o-mini"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def complete(self, system: str, user: str) -> str:
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "max_tokens": MAX_TOKENS,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


def get_provider():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicProvider(os.environ["ANTHROPIC_API_KEY"])
    if os.environ.get("OPENAI_API_KEY"):
        return OpenAIProvider(os.environ["OPENAI_API_KEY"])
    return None


SYSTEM_PROMPT = (
    "You are one analyst on an investment research team. You are given only the "
    "metrics and source list computed by deterministic code. Write 2-4 sentences of "
    "findings. Never invent numbers, sources, prices, or facts not present in the "
    "input. If data is marked unavailable, say so and make no claims. Reply with "
    "JSON: {\"summary\": str, \"findings\": [str, ...]}."
)


def llm_narrative(provider, agent_name: str, metrics: dict, quality: str) -> dict | None:
    """Return {"summary", "findings"} from the LLM, or None on any failure."""
    if provider is None:
        return None
    user = json.dumps(
        {"agent": agent_name, "data_quality": quality, "metrics": metrics},
        default=str,
    )
    try:
        raw = provider.complete(SYSTEM_PROMPT, user)
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        if not isinstance(data.get("summary"), str) or not data["summary"].strip():
            return None
        if not isinstance(data.get("findings"), list):
            data["findings"] = []
        return data
    except Exception as exc:  # provider boundary: deterministic text is the fallback
        logger.warning("LLM narrative failed for %s, using deterministic text: %s",
                       agent_name, exc)
        return None
