"""10-minute 16kHz PCM WAV podcast slicer, parallel Muse Ember audio miner, and sub-second diarizer."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any

import httpx

from machines.clients.ember import EmberClient
from machines.config import ROOT_DIR, assert_disk_headroom
from machines.ingest.arxiv import (
    ATOM_MINING_RESPONSE_FORMAT,
    ATOM_TYPES,
    ROLE_AFFINITIES,
    USER_AGENT,
    run_paced_subprocess,
)
from machines.ingest.web_archival import partition_atoms_by_role
from machines.schema import Artifact, Atom, make_short_id

PODCAST_MINER_SYSTEM_PROMPT = """You are the Oral History Forensic Miner for *The Book of the Machines*, an archival monograph on artificial intelligence.

Listen carefully to this podcast/interview audio window and extract high-signal primary Atoms:
- Capture candid admissions, concrete engineering details, dated predictions, disagreements, new jargon coinages, and verbatim quotes.
- Anchor `locator` to the provided chunk wall-clock window (e.g. "[00:00-10:00] ~03:45").
- Transcribe spoken quotes faithfully in `verbatim_excerpt` and summarize the historical/technical claim in `summary`.
- If the audio contains pure tone, music, or silence with no speech, emit a single accurate `artifact_detail` atom describing the audio signal without inventing spoken words.
- Partition atoms across `spine`, `systems_builder`, `long_duree_historian`, `ethnographer`, and `adversarial_auditor`.
- For dated forecasts, set `atom_type` to `prediction` and populate `target_date` and `falsifiable_condition`; otherwise set both to `null`.
"""


def _fmt_mm_ss(total_seconds: int) -> str:
    mins = total_seconds // 60
    secs = total_seconds % 60
    return f"{mins:02d}:{secs:02d}"


def format_chunk_window(chunk_index: int, segment_seconds: int = 600) -> str:
    """Format exact wall-clock window label, e.g. '[00:00-10:00]', '[10:00-20:00]'."""
    start_s = chunk_index * segment_seconds
    end_s = (chunk_index + 1) * segment_seconds
    return f"[{_fmt_mm_ss(start_s)}-{_fmt_mm_ss(end_s)}]"


def slice_audio_to_16khz_wav_chunks(
    audio_path: Path,
    out_dir: Path,
    *,
    segment_seconds: int = 600,
    min_free_gb: float = 10.0,
) -> list[tuple[int, str, Path]]:
    """Slice audio into 10-minute mono 16kHz PCM WAV segments via paced ffmpeg."""
    assert_disk_headroom(min_free_gb, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_pattern = out_dir / "chunk_%04d.wav"
    run_paced_subprocess(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(audio_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            "-f",
            "segment",
            "-segment_time",
            str(segment_seconds),
            str(out_pattern),
        ],
        timeout=300.0,
    )
    chunk_files = sorted(out_dir.glob("chunk_*.wav"))
    return [
        (idx, format_chunk_window(idx, segment_seconds), wav_file)
        for idx, wav_file in enumerate(chunk_files)
    ]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _word_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) >= 3}


def _enrich_chunk_atoms_with_diarization(
    chunk_index: int,
    segment_seconds: int,
    window_label: str,
    chunk_atoms: list[Atom],
    asr_result: dict[str, Any],
) -> list[Atom]:
    """Attach exact global sub-second startMs..endMs quote boundaries from diarized turns."""
    turns = asr_result.get("turns") or []
    if not turns or not chunk_atoms:
        return chunk_atoms

    base_offset_ms = chunk_index * segment_seconds * 1000
    enriched: list[Atom] = []
    for atom in chunk_atoms:
        atom_words = _word_tokens(atom.verbatim_excerpt) | _word_tokens(atom.summary)
        best_turn: dict[str, Any] | None = None
        best_overlap = -1
        for t in turns:
            t_words = _word_tokens(str(t.get("transcript") or ""))
            overlap = len(atom_words & t_words)
            if overlap > best_overlap:
                best_overlap = overlap
                best_turn = t
        if best_turn is not None:
            start_ms = base_offset_ms + int(best_turn.get("startMs") or 0)
            end_ms = base_offset_ms + int(best_turn.get("endMs") or 0)
            speaker = str(best_turn.get("speaker") or "A")
            new_locator = f"{window_label} {start_ms}ms-{end_ms}ms (Speaker {speaker})"
            enriched.append(
                Atom.create(
                    artifact_id=atom.artifact_id,
                    atom_type=atom.atom_type,
                    locator=new_locator,
                    verbatim_excerpt=atom.verbatim_excerpt,
                    summary=atom.summary,
                    entities=atom.entities,
                    role_affinity=atom.role_affinity,
                    target_date=atom.target_date,
                    falsifiable_condition=atom.falsifiable_condition,
                )
            )
        else:
            enriched.append(atom)
    return enriched


def ingest_podcast_audio(
    ember: EmberClient,
    *,
    audio_path: Path | None = None,
    audio_url: str | None = None,
    title: str = "Podcast Oral History",
    source_id: str = "podcast_rss",
    canonical_url: str = "",
    published_at: str = "",
    authors: list[str] | None = None,
    scratch_dir: Path | None = None,
    segment_seconds: int = 600,
    max_workers: int = 4,
    diarize_high_signal: bool = False,
    diarize_chunk_indices: list[int] | None = None,
    max_diarized_chunks: int = 2,
    min_free_gb: float = 10.0,
    prompt_cache_key: str = "botm-podcast-mine-v1",
) -> tuple[Artifact, list[Atom]]:
    """Slice audio into 10-min 16kHz WAV windows, mine Atoms in parallel via Muse Ember, and clean temp media."""
    if audio_path is None and not audio_url:
        raise ValueError("Provide either `audio_path` or `audio_url`.")

    base_scratch = scratch_dir or (ROOT_DIR / "scratch")
    assert_disk_headroom(min_free_gb, base_scratch)
    base_scratch.mkdir(parents=True, exist_ok=True)
    job_dir = base_scratch / f"podcast_{uuid.uuid4().hex[:10]}"
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        if audio_path is not None:
            local_source = Path(audio_path)
            if not local_source.exists():
                raise FileNotFoundError(f"Audio file does not exist: {local_source}")
        else:
            assert_disk_headroom(min_free_gb, base_scratch)
            local_source = job_dir / "downloaded_source_audio"
            with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=180.0, follow_redirects=True) as client:
                with client.stream("GET", str(audio_url)) as resp:
                    resp.raise_for_status()
                    with open(local_source, "wb") as out_f:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                            out_f.write(chunk)

        sha = _sha256_file(local_source)
        pub_date = (published_at or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        url_val = canonical_url or audio_url or f"file://{local_source.name}"
        artifact = Artifact(
            artifact_id=make_short_id("art", source_id, url_val, sha[:16]),
            source_id=source_id,
            title=title,
            canonical_url=url_val,
            published_at=pub_date,
            media_type="audio",
            content_sha256=sha,
            authors=list(authors or []),
        )

        chunks_dir = job_dir / "chunks_16khz"
        chunks = slice_audio_to_16khz_wav_chunks(
            local_source,
            chunks_dir,
            segment_seconds=segment_seconds,
            min_free_gb=min_free_gb,
        )

        def _mine_single_chunk(idx: int, win_lbl: str, wav_file: Path) -> tuple[int, list[Atom]]:
            user_prompt = (
                f"Podcast / Oral History: {title}\n"
                f"Published: {pub_date}\n"
                f"Speakers / Hosts: {', '.join(artifact.authors) if artifact.authors else 'Unknown'}\n"
                f"Exact Chunk Wall-Clock Window: {win_lbl}\n\n"
                f"Extract primary Atoms from this audio window and prefix every locator with {win_lbl}."
            )
            res = ember.mine_audio_wav(
                wav_path=wav_file,
                system_prompt=PODCAST_MINER_SYSTEM_PROMPT,
                user_prompt=user_prompt,
                reasoning_effort="low",
                response_format=ATOM_MINING_RESPONSE_FORMAT,
                prompt_cache_key=prompt_cache_key,
            )
            payload = json.loads(res.text)
            chunk_atoms: list[Atom] = []
            for r_idx, row in enumerate(payload.get("atoms") or []):
                excerpt = re.sub(r"\s+", " ", str(row.get("verbatim_excerpt") or "")).strip()
                summary = re.sub(r"\s+", " ", str(row.get("summary") or "")).strip()
                if not excerpt and not summary:
                    continue
                raw_loc = re.sub(r"\s+", " ", str(row.get("locator") or "")).strip()
                locator = raw_loc if win_lbl in raw_loc else (f"{win_lbl} {raw_loc}".strip())
                role = str(row.get("role_affinity") or ROLE_AFFINITIES[r_idx % len(ROLE_AFFINITIES)])
                if role not in ROLE_AFFINITIES:
                    role = ROLE_AFFINITIES[r_idx % len(ROLE_AFFINITIES)]
                atype = str(row.get("atom_type") or "claim")
                if atype not in ATOM_TYPES:
                    atype = "claim"
                chunk_atoms.append(
                    Atom.create(
                        artifact_id=artifact.artifact_id,
                        atom_type=atype,
                        locator=locator,
                        verbatim_excerpt=excerpt or summary,
                        summary=summary or excerpt,
                        entities=[str(e) for e in (row.get("entities") or []) if str(e).strip()],
                        role_affinity=role,
                        target_date=row.get("target_date") or None,
                        falsifiable_condition=row.get("falsifiable_condition") or None,
                    )
                )
            return idx, chunk_atoms

        atoms_by_chunk: dict[int, list[Atom]] = {}
        worker_count = max(1, min(max_workers, len(chunks)))
        with ThreadPoolExecutor(max_workers=worker_count) as pool:
            futures = {
                pool.submit(_mine_single_chunk, idx, win_lbl, wav_file): (idx, win_lbl, wav_file)
                for idx, win_lbl, wav_file in chunks
            }
            for fut in as_completed(futures):
                c_idx, mined_list = fut.result()
                atoms_by_chunk[c_idx] = mined_list

        # Optional sub-second diarization on flagged high-signal chunks
        flagged_indices: list[int] = []
        if diarize_chunk_indices is not None:
            flagged_indices = [i for i in diarize_chunk_indices if 0 <= i < len(chunks)]
        elif diarize_high_signal:
            scored_chunks: list[tuple[int, int]] = []
            for idx, _, _ in chunks:
                catoms = atoms_by_chunk.get(idx, [])
                high_sig = sum(
                    2 if a.atom_type in {"verbatim_quote", "prediction"} else 1
                    for a in catoms
                )
                if high_sig > 0:
                    scored_chunks.append((high_sig, idx))
            scored_chunks.sort(key=lambda pair: (-pair[0], pair[1]))
            flagged_indices = [idx for _, idx in scored_chunks[:max_diarized_chunks]]

        chunk_lookup = {idx: (win_lbl, wav_file) for idx, win_lbl, wav_file in chunks}
        for c_idx in flagged_indices:
            win_lbl, wav_file = chunk_lookup[c_idx]
            asr_data = ember.diarize_wav(wav_file)
            atoms_by_chunk[c_idx] = _enrich_chunk_atoms_with_diarization(
                c_idx,
                segment_seconds,
                win_lbl,
                atoms_by_chunk.get(c_idx, []),
                asr_data,
            )

        ordered_atoms: list[Atom] = []
        seen_ids: set[str] = set()
        for idx in sorted(atoms_by_chunk.keys()):
            for atom in atoms_by_chunk[idx]:
                if atom.atom_id not in seen_ids:
                    seen_ids.add(atom.atom_id)
                    ordered_atoms.append(atom)

        return artifact, partition_atoms_by_role(ordered_atoms)
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
