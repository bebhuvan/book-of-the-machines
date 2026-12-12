"""Configuration, environment loading, and disk-space safety guardrails."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]


def load_dotenv(env_path: Path | None = None) -> dict[str, str]:
    path = env_path or (ROOT_DIR / ".env")
    loaded: dict[str, str] = {}
    if path.exists():
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            loaded[k] = v
            os.environ.setdefault(k, v)
    return loaded


@dataclass(frozen=True)
class Settings:
    root_dir: Path
    state_db: Path
    corpus_dir: Path
    inbox_dir: Path
    scratch_dir: Path
    meta_api_key: str
    meta_base_url: str
    meta_model: str
    subq_api_key: str
    subq_base_url: str
    subq_savant_model: str
    subq_snap_model: str
    mimo_api_key: str = ""
    mimo_base_url: str = "https://api.xiaomimimo.com/v1"
    mimo_tts_model: str = "mimo-v2.5-tts"
    mimo_tts_voicedesign_model: str = "mimo-v2.5-tts-voicedesign"
    mimo_chat_model: str = "mimo-v2.6-pro"
    min_free_disk_gb: float = 10.0

    @classmethod
    def load(cls, root: Path = ROOT_DIR) -> "Settings":
        load_dotenv(root / ".env")
        return cls(
            root_dir=root,
            state_db=root / "state" / "ledger.db",
            corpus_dir=root / "corpus",
            inbox_dir=root / "inbox",
            scratch_dir=root / "scratch",
            meta_api_key=os.environ.get("META_API_KEY", ""),
            meta_base_url=os.environ.get("META_API_BASE_URL", "https://api.meta.ai/v1").rstrip("/"),
            meta_model=os.environ.get("META_MODEL", "muse-ember-1.1"),
            subq_api_key=os.environ.get("SUBQ_API_KEY", ""),
            subq_base_url=os.environ.get("SUBQ_API_BASE_URL", "https://api.subq.ai/v1").rstrip("/"),
            subq_savant_model=os.environ.get("SUBQ_SAVANT_MODEL", "subq-savant-1.4"),
            subq_snap_model=os.environ.get("SUBQ_SNAP_MODEL", "subq-snap-1.3"),
            mimo_api_key=os.environ.get("MIMO_API_KEY", ""),
            mimo_base_url=os.environ.get("MIMO_API_BASE_URL", "https://api.xiaomimimo.com/v1").rstrip("/"),
            mimo_tts_model=os.environ.get("MIMO_TTS_MODEL", "mimo-v2.5-tts"),
            mimo_tts_voicedesign_model=os.environ.get("MIMO_TTS_VOICEDESIGN_MODEL", "mimo-v2.5-tts-voicedesign"),
            mimo_chat_model=os.environ.get("MIMO_CHAT_MODEL", "mimo-v2.6-pro"),
        )


def free_disk_gb(path: Path = ROOT_DIR) -> float:
    target = path if path.exists() else path.parent
    usage = shutil.disk_usage(target)
    return usage.free / (1024**3)


def assert_disk_headroom(min_free_gb: float = 10.0, path: Path = ROOT_DIR) -> float:
    free_gb = free_disk_gb(path)
    if free_gb < min_free_gb:
        raise RuntimeError(
            f"Disk guardrail tripped: {free_gb:.2f} GiB free (< {min_free_gb:.1f} GiB required). "
            "Prune scratch/ before ingesting media."
        )
    return free_gb
