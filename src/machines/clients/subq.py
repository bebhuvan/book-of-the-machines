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
        timeout: float = 180.0,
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
        }
        if response_format is not None:
            payload["response_format"] = response_format

        last_err: Exception | None = None
        for attempt in range(max_retries):
            r = self._client.post("/chat/completions", json=payload)
            if r.status_code == 429 or r.status_code >= 500:
                delay = min(1.0 * (2**attempt), 15.0) + random.uniform(0, 0.5)
                last_err = RuntimeError(f"SubQ Savant HTTP {r.status_code}: {r.text[:400]}")
                time.sleep(delay)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"SubQ Savant HTTP {r.status_code}: {r.text[:600]}")
            return (r.json()["choices"][0]["message"]["content"] or "").strip()
        raise last_err or RuntimeError("SubQ Savant failed after retries")
