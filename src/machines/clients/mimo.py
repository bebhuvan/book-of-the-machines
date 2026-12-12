"""Xiaomi MiMo API client: English TTS (`mimo-v2.5-tts` / `voicedesign`) and `mimo-v2.6-pro` chat."""

from __future__ import annotations

import base64
import random
import time
from typing import Any

import httpx

ENGLISH_PRESET_VOICES = ("Mia", "Chloe", "Milo", "Dean")


class MimoClient:
    """Client for Xiaomi MiMo (`https://api.xiaomimimo.com/v1`)."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.xiaomimimo.com/v1",
        tts_model: str = "mimo-v2.5-tts",
        voicedesign_model: str = "mimo-v2.5-tts-voicedesign",
        chat_model: str = "mimo-v2.6-pro",
        timeout: float = 120.0,
    ) -> None:
        if not api_key:
            raise ValueError("MIMO_API_KEY is missing. Set it in .env.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.tts_model = tts_model
        self.voicedesign_model = voicedesign_model
        self.chat_model = chat_model
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "MimoClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def list_models(self) -> list[str]:
        r = self._client.get("/models")
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    def _post_chat_with_retry(self, payload: dict[str, Any], *, max_retries: int = 4) -> dict[str, Any]:
        last_err: Exception | None = None
        for attempt in range(max_retries):
            try:
                r = self._client.post("/chat/completions", json=payload)
                if r.status_code == 429 or r.status_code >= 500:
                    delay = min(1.0 * (2**attempt), 14.0) + random.uniform(0, 0.4)
                    last_err = RuntimeError(f"MiMo HTTP {r.status_code}: {r.text[:400]}")
                    time.sleep(delay)
                    continue
                if r.status_code >= 400:
                    raise RuntimeError(f"MiMo HTTP {r.status_code}: {r.text[:600]}")
                return r.json()
            except httpx.ReadTimeout as exc:
                last_err = exc
                time.sleep(min(1.5 * (2**attempt), 14.0))
                continue
        raise last_err or RuntimeError("MiMo request failed after retries")

    def synthesize_speech_mp3(
        self,
        text: str,
        *,
        voice: str = "Mia",
        style_instruction: str | None = None,
        use_voicedesign: bool = False,
    ) -> bytes:
        """Synthesize English speech MP3 bytes using explicit English voice or voice design."""
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValueError("Cannot synthesize empty TTS text")

        if use_voicedesign:
            style = style_instruction or (
                "Calm, articulate English documentary narrator with warm broadcast cadence, "
                "clear international diction, and unhurried documentary pacing."
            )
            payload: dict[str, Any] = {
                "model": self.voicedesign_model,
                "messages": [
                    {"role": "user", "content": style},
                    {"role": "assistant", "content": cleaned},
                ],
                "audio": {"format": "mp3"},
            }
        else:
            chosen_voice = voice if voice in ENGLISH_PRESET_VOICES else "Mia"
            messages: list[dict[str, str]] = []
            if style_instruction:
                messages.append({"role": "user", "content": style_instruction})
            messages.append({"role": "assistant", "content": cleaned})
            payload = {
                "model": self.tts_model,
                "messages": messages,
                "audio": {"voice": chosen_voice, "format": "mp3"},
            }

        data = self._post_chat_with_retry(payload)
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        audio_b64 = ((msg.get("audio") or {}).get("data")) or ""
        if not audio_b64:
            raise RuntimeError(f"MiMo TTS returned empty audio payload: {data}")
        return base64.b64decode(audio_b64)

    def chat_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model: str | None = None,
        max_tokens: int = 2048,
        temperature: float = 0.7,
    ) -> str:
        """Generate text from `mimo-v2.6-pro` (for signed multi-model Guest Dispatches)."""
        payload: dict[str, Any] = {
            "model": model or self.chat_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        data = self._post_chat_with_retry(payload)
        msg = (data.get("choices") or [{}])[0].get("message") or {}
        return str(msg.get("content") or "").strip()
