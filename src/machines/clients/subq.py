"""SubQ API client: SubQ Snap 1.3 (/v1/systemone calibrated decisions) & SubQ Savant 1.4 (4M context)."""

from __future__ import annotations

import random
import time
from typing import Any

import httpx


class SubQClient:
    """Client for Subquadratic's SubQ Snap 1.3 and SubQ Savant 1.4 models."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.subq.ai/v1",
        snap_model: str = "subq-snap-1.3",
        savant_model: str = "subq-savant-1.4",
        timeout: float = 600.0,
    ) -> None:
        if not api_key:
            raise ValueError("SUBQ_API_KEY is missing. Set it in .env.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.snap_model = snap_model
        self.savant_model = savant_model
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "SubQClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def list_models(self) -> list[str]:
        r = self._client.get("/models")
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    def decide(
        self,
        state: Any,
        questions: dict[str, dict[str, Any]],
        *,
        model: str | None = None,
        max_retries: int = 4,
    ) -> dict[str, Any]:
        """Run calibrated noul/choice/score questions via POST /v1/systemone (SubQ Snap 1.3)."""
        payload = {
            "model": model or self.snap_model,
            "state": state,
            "questions": questions,
        }
        last_err: Exception | None = None
        for attempt in range(max_retries):
            r = self._client.post("/systemone", json=payload)
            if r.status_code == 429 or r.status_code >= 500:
                delay = min(0.6 * (2**attempt), 12.0) + random.uniform(0, 0.35)
                last_err = RuntimeError(f"SubQ Snap HTTP {r.status_code}: {r.text[:400]}")
                time.sleep(delay)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"SubQ Snap HTTP {r.status_code}: {r.text[:600]}")
            return r.json().get("answers", {})
        raise last_err or RuntimeError("SubQ Snap decision failed after retries")

    def savant_chat(
        self,
        messages: list[dict[str, Any]],
        *,
        reasoning_effort: str = "high",
        response_format: dict[str, Any] | None = None,
        max_retries: int = 4,
    ) -> str:
        """Call 4M-context SubQ Savant 1.4 (enforcing SubQ's temperature=1 & effort in low/high/max)."""
        if reasoning_effort not in {"low", "high", "max"}:
            raise ValueError("SubQ Savant accepts reasoning_effort in {'low', 'high', 'max'} only.")
        payload: dict[str, Any] = {
            "model": self.savant_model,
            "reasoning_effort": reasoning_effort,
            "messages": messages,
            "stream": True,
        }
        if response_format is not None:
            payload["response_format"] = response_format

        last_err: Exception | None = None
        for attempt in range(max_retries):
            try:
                with self._client.stream("POST", "/chat/completions", json=payload) as r:
                    if r.status_code == 429 or r.status_code >= 500:
                        body = r.read().decode("utf-8", errors="replace")
                        delay = min(1.0 * (2**attempt), 15.0) + random.uniform(0, 0.5)
                        last_err = RuntimeError(f"SubQ Savant HTTP {r.status_code}: {body[:400]}")
                        time.sleep(delay)
                        continue
                    if r.status_code >= 400:
                        body = r.read().decode("utf-8", errors="replace")
                        raise RuntimeError(f"SubQ Savant HTTP {r.status_code}: {body[:600]}")

                    import json as _json

                    chunks: list[str] = []
                    raw_lines: list[str] = []
                    for line in r.iter_lines():
                        if not line:
                            continue
                        raw_lines.append(line)
                        if line.startswith("data: "):
                            data_str = line[6:].strip()
                            if data_str == "[DONE]":
                                break
                            evt = _json.loads(data_str)
                            choices = evt.get("choices") or []
                            if choices:
                                delta = choices[0].get("delta") or {}
                                content = delta.get("content")
                                if content:
                                    chunks.append(str(content))
                    if chunks:
                        return "".join(chunks).strip()
                    joined = "\n".join(raw_lines).strip()
                    if joined.startswith("{"):
                        parsed_full = _json.loads(joined)
                        return (parsed_full["choices"][0]["message"]["content"] or "").strip()
                    return ""
            except httpx.ReadTimeout as exc:
                last_err = exc
                time.sleep(min(2.0 * (2**attempt), 15.0))
                continue
        raise last_err or RuntimeError("SubQ Savant failed after retries")
