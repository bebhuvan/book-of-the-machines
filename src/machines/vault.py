"""Append-only, Git-tracked JSONL persistence for the open-source `vault/` knowledge memory."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from machines.schema import Artifact, Atom

MAX_EXCERPT_CHARS = 1200


def _fair_use_truncate(text: str, max_chars: int = MAX_EXCERPT_CHARS) -> str:
    """Enforce strict fair-use cap on verbatim excerpts at word boundaries."""
    cleaned = (text or "").strip()
    if len(cleaned) <= max_chars:
        return cleaned
    clipped = cleaned[: max_chars - 3].rsplit(" ", 1)[0].rstrip()
    return f"{clipped}..."


def _read_jsonl_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def append_to_vault(
    vault_dir: Path,
    artifacts: list[Artifact],
    atoms: list[Atom],
    *,
    month_bucket: str | None = None,
) -> dict[str, Any]:
    """Append deduplicated primary artifacts and atoms to `vault/<YYYY-MM>/*.jsonl`."""
    bucket = month_bucket or datetime.now(timezone.utc).strftime("%Y-%m")
    bucket_dir = vault_dir / bucket
    bucket_dir.mkdir(parents=True, exist_ok=True)

    art_path = bucket_dir / "artifacts.jsonl"
    atm_path = bucket_dir / "atoms.jsonl"

    existing_art_ids: set[str] = set()
    existing_art_hashes: set[str] = set()
    for row in _read_jsonl_rows(art_path):
        if row.get("artifact_id"):
            existing_art_ids.add(str(row["artifact_id"]))
        if row.get("content_sha256"):
            existing_art_hashes.add(str(row["content_sha256"]))

    existing_atom_ids: set[str] = {
        str(row["atom_id"]) for row in _read_jsonl_rows(atm_path) if row.get("atom_id")
    }

    art_lines: list[str] = []
    for art in artifacts:
        if art.artifact_id in existing_art_ids or art.content_sha256 in existing_art_hashes:
            continue
        existing_art_ids.add(art.artifact_id)
        existing_art_hashes.add(art.content_sha256)
        art_lines.append(json.dumps(art.to_dict(), ensure_ascii=False))

    atm_lines: list[str] = []
    for atom in atoms:
        if atom.atom_id in existing_atom_ids:
            continue
        existing_atom_ids.add(atom.atom_id)
        payload = atom.to_dict()
        payload["verbatim_excerpt"] = _fair_use_truncate(str(payload.get("verbatim_excerpt", "")))
        atm_lines.append(json.dumps(payload, ensure_ascii=False))

    if art_lines:
        with art_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(art_lines) + "\n")
    if atm_lines:
        with atm_path.open("a", encoding="utf-8") as f:
            f.write("\n".join(atm_lines) + "\n")

    return {
        "artifacts_written": len(art_lines),
        "atoms_written": len(atm_lines),
        "bucket": bucket,
    }


def load_vault(vault_dir: Path) -> tuple[list[Artifact], list[Atom]]:
    """Load all artifacts and atoms from `vault/*/*.jsonl` in deterministic order."""
    if not vault_dir.exists():
        return [], []

    artifacts_by_id: dict[str, Artifact] = {}
    for p in sorted(vault_dir.glob("*/artifacts.jsonl")):
        for row in _read_jsonl_rows(p):
            art = Artifact.from_dict(row)
            artifacts_by_id.setdefault(art.artifact_id, art)

    atoms_by_id: dict[str, Atom] = {}
    for p in sorted(vault_dir.glob("*/atoms.jsonl")):
        for row in _read_jsonl_rows(p):
            atom = Atom.from_dict(row)
            atoms_by_id.setdefault(atom.atom_id, atom)

    return list(artifacts_by_id.values()), list(atoms_by_id.values())
