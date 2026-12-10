"""Meta Model API client (Muse Ember 1.1, Muse Image 1.0, Muse Voice Transcribe 1.0)."""

from __future__ import annotations

import base64
import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx


@dataclass
class LLMCallResult:
    text: str
    model: str
    latency_s: float
    input_tokens: int
    cached_tokens: int
    output_tokens: int
    reasoning_tokens: int
    rate_limits: dict[str, str]


class EmberClient:
    """Prefix-cache-aware client for Meta Model API."""

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.meta.ai/v1",
        default_model: str = "muse-ember-1.1",
        timeout: float = 180.0,
    ) -> None:
        if not api_key:
            raise ValueError("META_API_KEY is missing. Set it in .env.")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.default_model = default_model
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {self.api_key}"},
            timeout=timeout,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "EmberClient":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def list_models(self) -> list[str]:
        r = self._client.get("/models")
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        model: str | None = None,
        reasoning_effort: str = "high",
        response_format: dict[str, Any] | None = None,
        prompt_cache_key: str | None = None,
        max_tokens: int | None = None,
        max_retries: int = 4,
    ) -> LLMCallResult:
        if reasoning_effort == "none":
            raise ValueError("Muse reasoning models reject reasoning_effort='none'; use 'minimal' instead.")

        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "reasoning_effort": reasoning_effort,
            "messages": messages,
        }
        if response_format is not None:
            payload["response_format"] = response_format
        if prompt_cache_key:
            payload["prompt_cache_key"] = prompt_cache_key
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        last_err: Exception | None = None
        for attempt in range(max_retries):
            t0 = time.perf_counter()
            r = self._client.post("/chat/completions", json=payload)
            dt = time.perf_counter() - t0
            if r.status_code == 429 or r.status_code >= 500:
                retry_after = float(r.headers.get("Retry-After", 0) or 0)
                delay = max(retry_after, min(0.75 * (2**attempt), 15.0) + random.uniform(0, 0.4))
                last_err = RuntimeError(f"HTTP {r.status_code}: {r.text[:400]}")
                time.sleep(delay)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:600]}")

            data = r.json()
            text = (data["choices"][0]["message"]["content"] or "").strip()
            usage = data.get("usage", {})
            rl = {k: v for k, v in r.headers.items() if "ratelimit" in k.lower()}
            return LLMCallResult(
                text=text,
                model=data.get("model", payload["model"]),
                latency_s=dt,
                input_tokens=int(usage.get("prompt_tokens") or 0),
                cached_tokens=int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0),
                output_tokens=int(usage.get("completion_tokens") or 0),
                reasoning_tokens=int((usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0),
                rate_limits=rl,
            )
        raise last_err or RuntimeError("Ember chat failed after retries")

    def generate_swiss_frontispiece(self, concept_brief: str, out_path: Path, dark_ground: bool = False) -> Path:
        """Generate a strict Swiss minimalist constructivist chapter frontispiece via muse-image-1.0."""
        ground = "pure matte carbon black (#09090B)" if dark_ground else "stark pure architectural gallery white (#FFFFFF)"
        line_ink = "crisp off-white (#F4F4F5)" if dark_ground else "razor-sharp carbon black (#0A0A0B)"
        prompt = (
            f"Minimalist 1970s Swiss International Style & MIT Press monograph geometric frontispiece on a {ground} background "
            f"with at least 65% untouched negative space. Rendered exclusively in {line_ink} precision drafting hairlines "
            f"and fine architectural stipple, with exactly ONE restrained geometric focal element in International Signal Vermilion (#FF3B00). "
            f"Subject abstraction: {concept_brief}. "
            f"Flat 2D vector-like print clarity, Dieter Rams and Josef Muller-Brockmann restraint. "
            f"Strictly zero text, zero letters, zero numbers, zero paper grain, zero beige or parchment, zero gradients, zero 3D shading."
        )
        r = self._client.post(
            "/responses",
            json={"model": "muse-image-1.0", "input": prompt},
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Muse Image HTTP {r.status_code}: {r.text[:500]}")
        data = r.json()
        for item in data.get("output", []):
            if item.get("type") == "image_generation_call" and item.get("result"):
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_bytes(base64.b64decode(item["result"]))
                return out_path
        raise RuntimeError("Muse Image returned no image_generation_call output")

    def diarize_wav(
        self,
        wav_path: Path,
        keywords: list[str] | None = None,
        session_id: str = "botm-asr",
    ) -> dict[str, Any]:
        """Transcribe & diarize <=10-minute 16kHz/24kHz mono PCM WAV via muse-voice-transcribe-1.0."""
        req_meta: dict[str, Any] = {
            "mode": "DIARIZATION",
            "model": "muse-voice-transcribe-1.0",
            "audioEncoding": "WAV",
            "languageBias": ["English"],
        }
        if keywords:
            req_meta["keywords"] = keywords
        with open(wav_path, "rb") as f:
            r = self._client.post(
                f"/asr/transcribe?sessionId={session_id}",
                files={
                    "request": (None, json.dumps(req_meta), "application/json"),
                    "audio": (wav_path.name, f, "audio/wav"),
                },
            )
        if r.status_code >= 400:
            raise RuntimeError(f"Muse Voice Transcribe HTTP {r.status_code}: {r.text[:500]}")
        return r.json()

    def mine_pdf_images(
        self,
        png_paths: list[Path],
        system_prompt: str,
        user_prompt: str,
        *,
        reasoning_effort: str = "low",
        response_format: dict[str, Any] | None = None,
        prompt_cache_key: str | None = None,
    ) -> LLMCallResult:
        """Send rendered 180-DPI PDF page PNGs as base64 image_url content blocks to muse-ember-1.1."""
        if not png_paths:
            raise ValueError("png_paths must contain at least one PNG file path.")
        user_content: list[dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for p in png_paths:
            b64_png = base64.b64encode(Path(p).read_bytes()).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{b64_png}"},
                }
            )
        return self.chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            reasoning_effort=reasoning_effort,
            response_format=response_format,
            prompt_cache_key=prompt_cache_key,
        )

    def mine_audio_wav(
        self,
        wav_path: Path,
        system_prompt: str,
        user_prompt: str,
        *,
        reasoning_effort: str = "low",
        response_format: dict[str, Any] | None = None,
        prompt_cache_key: str | None = None,
    ) -> LLMCallResult:
        """Mine a <=10-min 16kHz mono PCM WAV natively via input_audio, with diarize_wav fallback on 4xx."""
        wav_file = Path(wav_path)
        b64_wav = base64.b64encode(wav_file.read_bytes()).decode("ascii")
        user_content: list[dict[str, Any]] = [
            {"type": "text", "text": user_prompt},
            {
                "type": "input_audio",
                "input_audio": {"data": b64_wav, "format": "wav"},
            },
        ]
        try:
            return self.chat(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
                reasoning_effort=reasoning_effort,
                response_format=response_format,
                prompt_cache_key=prompt_cache_key,
            )
        except RuntimeError as exc:
            err_msg = str(exc)
            is_format_4xx = err_msg.startswith("HTTP 4") and not err_msg.startswith(
                ("HTTP 401", "HTTP 403")
            )
            if not is_format_4xx:
                raise
            asr = self.diarize_wav(wav_file)
            turns = asr.get("turns") or []
            if turns:
                lines = [
                    f"[{t.get('startMs', 0)}ms-{t.get('endMs', 0)}ms] Speaker {t.get('speaker', '?')}: {t.get('transcript', '')}"
                    for t in turns
                ]
                transcript_text = "\n".join(lines)
            else:
                transcript_text = str(
                    asr.get("transcript") or "(no discernible speech in audio chunk)"
                )
            return self.chat(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": f"{user_prompt}\n\n[DIARIZED AUDIO TRANSCRIPT]\n{transcript_text}",
                    },
                ],
                reasoning_effort=reasoning_effort,
                response_format=response_format,
                prompt_cache_key=prompt_cache_key,
            )
