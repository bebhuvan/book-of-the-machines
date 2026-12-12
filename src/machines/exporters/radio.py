"""Documentary Radio Podcast Exporter (Episode Scripts, Cue Sheets, Audio Slicing & RSS 2.0 Feed).

Produces for each compiled chapter in corpus/strata/:
- episodes/epXX_<slug>.json: Structured Documentary Radio script & cue sheet with segment timings.
- episodes/epXX_<slug>.md: Human-readable Swiss archival broadcast cue sheet interleaving
  [NARRATOR — THE CHRONICLER], [PRIMARY AUDIO/TEXT RECEIPT — locator], and
  [CHORUS — SYSTEMS / HISTORY / ETHNOGRAPHY / AUDIT].
- episodes/epXX_<slug>.mp3: Playable MP3 broadcast track (when render_audio=True).
- feed.xml: Standards-compliant Podcast RSS 2.0 + iTunes XML feed with exact MP3 byte lengths,
  durations, and chapter provenance notes.
"""

from __future__ import annotations

import html
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from machines.clients.mimo import MimoClient
from machines.config import assert_disk_headroom
from machines.schema import (
    Artifact,
    Atom,
    ChapterAST,
    LensGloss,
    discover_chapter_dirs,
    load_chapter_bundle,
)

CHORUS_LABEL_MAP: dict[str, str] = {
    "systems_builder": "SYSTEMS",
    "systems": "SYSTEMS",
    "long_duree_historian": "HISTORY",
    "historian": "HISTORY",
    "history": "HISTORY",
    "ethnographer": "ETHNOGRAPHY",
    "ethnography": "ETHNOGRAPHY",
    "adversarial_auditor": "AUDIT",
    "auditor": "AUDIT",
    "audit": "AUDIT",
}


def _paced_cmd(args: list[str]) -> list[str]:
    if shutil.which("nice"):
        return ["nice", "-n", "10", *args]
    return args


def _paced_env() -> dict[str, str]:
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = "2"
    return env


def _esc_xml(text: str) -> str:
    return html.escape(str(text), quote=True)


def _format_hms(seconds: float) -> str:
    total = max(1, int(round(seconds)))
    hrs = total // 3600
    mins = (total % 3600) // 60
    secs = total % 60
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"00:{mins:02d}:{secs:02d}"


def _format_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    mins = total // 60
    secs = total % 60
    return f"{mins:02d}:{secs:02d}"


def _estimate_speech_seconds(text: str, *, wpm: float = 152.0, min_sec: float = 3.5) -> float:
    words = len(text.split())
    raw = (words / (wpm / 60.0)) if words > 0 else min_sec
    return round(max(min_sec, raw), 2)


def _normalize_chorus_role(gloss: LensGloss) -> str:
    by_id = CHORUS_LABEL_MAP.get(gloss.lens_id.strip().lower())
    if by_id:
        return by_id
    by_lbl = CHORUS_LABEL_MAP.get(gloss.label.strip().lower())
    if by_lbl:
        return by_lbl
    return "SYSTEMS"


def _probe_audio_duration_sec(audio_path: Path, fallback_sec: float) -> float:
    if shutil.which("ffprobe"):
        cmd = [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0:
            val = res.stdout.strip()
            try:
                dur = float(val)
                if dur > 0:
                    return round(dur, 3)
            except ValueError:
                pass
    return round(max(0.5, fallback_sec), 3)


def slice_primary_audio_clip(
    source_media: Path,
    start_ms: int,
    end_ms: int,
    out_mp3: Path,
) -> Path:
    """Slice a primary audio/video receipt between [start_ms, end_ms] with 60ms fade-in/out."""
    source_media = Path(source_media)
    out_mp3 = Path(out_mp3)

    if not source_media.is_file():
        raise FileNotFoundError(f"Primary source media not found: {source_media}")
    if start_ms < 0 or end_ms <= start_ms:
        raise ValueError(f"Invalid clip window: start_ms={start_ms}, end_ms={end_ms} (require 0 <= start_ms < end_ms).")

    assert_disk_headroom(10.0)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)

    start_sec = start_ms / 1000.0
    duration_sec = (end_ms - start_ms) / 1000.0
    fade_sec = min(0.060, duration_sec / 2.0)
    fade_out_start = max(0.0, duration_sec - fade_sec)
    af_chain = (
        f"afade=t=in:st=0:d={fade_sec:.3f},"
        f"afade=t=out:st={fade_out_start:.3f}:d={fade_sec:.3f}"
    )

    tmp_dir = Path(tempfile.mkdtemp(prefix="botm_slice_"))
    try:
        tmp_mp3 = tmp_dir / "clip.mp3"
        cmd = _paced_cmd(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{start_sec:.3f}",
                "-t",
                f"{duration_sec:.3f}",
                "-i",
                str(source_media),
                "-vn",
                "-af",
                af_chain,
                "-ac",
                "1",
                "-ar",
                "44100",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(tmp_mp3),
            ]
        )
        subprocess.run(cmd, env=_paced_env(), check=True, capture_output=True)
        shutil.move(str(tmp_mp3), str(out_mp3))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    return out_mp3


def _build_episode_segments(
    ast: ChapterAST,
    atom_map: dict[str, Atom],
    artifact_map: dict[str, Artifact],
) -> list[dict[str, Any]]:
    """Construct interleaved Chronicler, Primary Receipt, and Chorus cue segments."""
    raw_segments: list[dict[str, Any]] = []

    intro_lines = [
        f"The Book of the Machines, Documentary Radio. Stratum {ast.stratum_roman}: "
        f"{ast.stratum_title or ast.stratum_id} ({ast.span}).",
        f"Chapter {ast.chapter_number:02d}: {ast.title}.",
    ]
    if ast.subtitle:
        intro_lines.append(ast.subtitle)
    if ast.epigraph_quote:
        attrib = f" — {ast.epigraph_attribution}" if ast.epigraph_attribution else ""
        intro_lines.append(f'Epigraph: "{ast.epigraph_quote}"{attrib}')
    if ast.opening_anchor:
        intro_lines.append(ast.opening_anchor)

    raw_segments.append(
        {
            "role": "narrator",
            "speaker": "THE CHRONICLER",
            "cue_tag": "[NARRATOR — THE CHRONICLER]",
            "section_label": "00.0 Cold Open",
            "text": " ".join(intro_lines),
            "locator": f"Edition {ast.edition}",
            "atom_ids": [],
            "artifact_title": "",
        }
    )

    emitted_receipt_atoms: set[str] = set()

    for sec in ast.sections:
        sec_header = f"{sec.number_label} {sec.title}".strip()
        for blk in sec.blocks:
            # 1. Narrator Spine prose
            raw_segments.append(
                {
                    "role": "narrator",
                    "speaker": "THE CHRONICLER",
                    "cue_tag": "[NARRATOR — THE CHRONICLER]",
                    "section_label": sec_header,
                    "text": blk.prose.strip(),
                    "locator": blk.block_id,
                    "atom_ids": list(blk.all_atom_ids),
                    "artifact_title": "",
                }
            )

            # 2. Interleaved Primary Audio/Text Receipts from bound atoms
            candidate_atoms: list[Atom] = []
            for aid in blk.all_atom_ids:
                atm = atom_map.get(aid)
                if atm and atm.verbatim_excerpt.strip() and aid not in emitted_receipt_atoms:
                    candidate_atoms.append(atm)
            # Prioritize verbatim_quote / prediction / metric receipts; include up to 2 per block
            candidate_atoms.sort(
                key=lambda a: (
                    0 if a.atom_type in ("verbatim_quote", "prediction", "metric") else 1,
                    a.atom_id,
                )
            )
            for atm in candidate_atoms[:2]:
                emitted_receipt_atoms.add(atm.atom_id)
                art = artifact_map.get(atm.artifact_id)
                art_label = (
                    f"{art.title} ({art.published_at})"
                    if art and art.published_at
                    else (art.title if art else atm.artifact_id)
                )
                loc = atm.locator or "primary-archive"
                raw_segments.append(
                    {
                        "role": "receipt",
                        "speaker": "PRIMARY RECEIPT",
                        "cue_tag": f"[PRIMARY AUDIO/TEXT RECEIPT — {loc}]",
                        "section_label": sec_header,
                        "text": f'"{atm.verbatim_excerpt.strip()}" — {art_label} [{atm.atom_id}]',
                        "locator": loc,
                        "atom_ids": [atm.atom_id],
                        "artifact_title": art_label,
                    }
                )

            # 3. Interleaved Fossil Rupture context (if present)
            for fossil in blk.fossils:
                raw_segments.append(
                    {
                        "role": "chorus",
                        "speaker": "HISTORY",
                        "cue_tag": "[CHORUS — HISTORY]",
                        "section_label": sec_header,
                        "text": (
                            f"Fossil Stratum (Superseded Edition {fossil.superseded_edition}): "
                            f'Former consensus held that "{fossil.former_belief.strip()}". '
                            f"Rupture: {fossil.rupture_note.strip()}"
                        ),
                        "locator": f"fossil:{fossil.superseded_edition}",
                        "atom_ids": list(fossil.breaking_atom_ids),
                        "artifact_title": "",
                    }
                )

            # 4. Interleaved Chorus Marginalia commentary
            for gloss in blk.glosses:
                chorus_tag = _normalize_chorus_role(gloss)
                raw_segments.append(
                    {
                        "role": "chorus",
                        "speaker": chorus_tag,
                        "cue_tag": f"[CHORUS — {chorus_tag}]",
                        "section_label": sec_header,
                        "text": f"{gloss.headline.strip()} — {gloss.body.strip()}",
                        "locator": gloss.stance,
                        "atom_ids": list(gloss.atom_ids),
                        "artifact_title": "",
                    }
                )

    # Ensure at least one Primary Receipt segment even if a chapter had atoms only in atoms.jsonl
    if not emitted_receipt_atoms and atom_map:
        first_atm = sorted(atom_map.values(), key=lambda a: a.atom_id)[0]
        art = artifact_map.get(first_atm.artifact_id)
        art_label = art.title if art else first_atm.artifact_id
        loc = first_atm.locator or "archive"
        raw_segments.append(
            {
                "role": "receipt",
                "speaker": "PRIMARY RECEIPT",
                "cue_tag": f"[PRIMARY AUDIO/TEXT RECEIPT — {loc}]",
                "section_label": "Primary Dossier",
                "text": f'"{first_atm.verbatim_excerpt.strip()}" — {art_label} [{first_atm.atom_id}]',
                "locator": loc,
                "atom_ids": [first_atm.atom_id],
                "artifact_title": art_label,
            }
        )

    outro_text = (
        f"End of Episode {ast.chapter_number:02d}, {ast.title}. "
        f"Compiled from {len(ast.all_referenced_atom_ids) or len(atom_map)} verified primary atoms "
        f"across {len(artifact_map)} archival artifacts. Edition {ast.edition}, Machines Press."
    )
    raw_segments.append(
        {
            "role": "narrator",
            "speaker": "THE CHRONICLER",
            "cue_tag": "[NARRATOR — THE CHRONICLER]",
            "section_label": "99.0 Colophon Sign-Off",
            "text": outro_text,
            "locator": "colophon",
            "atom_ids": [],
            "artifact_title": "",
        }
    )

    cursor_sec = 0.0
    timed_segments: list[dict[str, Any]] = []
    for idx, seg in enumerate(raw_segments, start=1):
        est_dur = _estimate_speech_seconds(seg["text"])
        start_s = round(cursor_sec, 2)
        end_s = round(cursor_sec + est_dur, 2)
        cursor_sec = end_s
        timed_segments.append(
            {
                "segment_index": idx,
                **seg,
                "start_sec": start_s,
                "end_sec": end_s,
                "estimated_duration_sec": est_dur,
            }
        )
    return timed_segments


def _render_cue_sheet_markdown(
    ast: ChapterAST,
    ep_stem: str,
    segments: list[dict[str, Any]],
    total_est_sec: float,
    artifacts: list[Artifact],
) -> str:
    lines: list[str] = [
        f"# Documentary Radio Cue Sheet — Episode {ast.chapter_number:02d}: {ast.title}",
        "",
        f"- **Episode ID:** `{ep_stem}`",
        f"- **Stratum:** Stratum {ast.stratum_roman} — {ast.stratum_title or ast.stratum_id} (`{ast.span}`)",
        f"- **Edition:** `{ast.edition}`",
        f"- **Estimated Broadcast Runtime:** `{_format_hms(total_est_sec)}` (`{total_est_sec:.1f}s` across `{len(segments)}` cues)",
        "",
        "---",
        "",
        "## Broadcast Script & Cue Sequence",
        "",
    ]

    for seg in segments:
        tc = f"{_format_mmss(seg['start_sec'])}–{_format_mmss(seg['end_sec'])}"
        atoms_note = f" · Atoms: `{', '.join(seg['atom_ids'])}`" if seg["atom_ids"] else ""
        lines.append(
            f"### `{tc}` ({seg['estimated_duration_sec']:.1f}s) · `{seg['cue_tag']}`"
        )
        lines.append(f"*{seg['section_label']}*{atoms_note}")
        lines.append("")
        if seg["role"] == "receipt":
            lines.append(f"> {seg['text']}")
        else:
            lines.append(seg["text"])
        lines.append("")

    if artifacts:
        lines.extend(
            [
                "---",
                "",
                "## Primary Archival Provenance",
                "",
            ]
        )
        for art in sorted(artifacts, key=lambda a: (a.published_at, a.artifact_id)):
            pub = f" ({art.published_at})" if art.published_at else ""
            url_part = f" — {art.canonical_url}" if art.canonical_url else ""
            lines.append(f"- `{art.artifact_id}`: **{art.title}**{pub}{url_part}")
        lines.append("")

    return "\n".join(lines)


MIMO_VOICE_BY_SPEAKER: dict[str, tuple[str, str]] = {
    "THE CHRONICLER": (
        "Mia",
        "Speak in clear, unhurried English documentary narration, measured and vivid.",
    ),
    "SYSTEMS": (
        "Milo",
        "Speak in crisp, analytical English technical commentary.",
    ),
    "HISTORY": (
        "Dean",
        "Speak in reflective, authoritative English historical commentary.",
    ),
    "ECONOMICS": (
        "Chloe",
        "Speak in lucid, grounded English economic analysis.",
    ),
    "ETHNOGRAPHY": (
        "Chloe",
        "Speak in grounded, human-centered English documentary reporting.",
    ),
    "AUDIT": (
        "Dean",
        "Speak in sharp, skeptical English investigative commentary.",
    ),
    "PRIMARY RECEIPT": (
        "Dean",
        "Read this archival primary quote in clear, restrained English.",
    ),
}


def _chunk_tts_text(text: str, max_chars: int = 900) -> list[str]:
    clean = " ".join((text or "").split())
    if len(clean) <= max_chars:
        return [clean] if clean else []
    chunks: list[str] = []
    cur = clean
    while len(cur) > max_chars:
        cut = cur[:max_chars].rfind(". ")
        if cut < 200:
            cut = cur[:max_chars].rfind(" ")
        if cut <= 0:
            cut = max_chars
        chunks.append(cur[: cut + 1].strip())
        cur = cur[cut + 1 :].strip()
    if cur:
        chunks.append(cur)
    return chunks


def _render_mimo_spoken_mp3(
    mimo: MimoClient,
    segments: list[dict[str, Any]],
    tmp_dir: Path,
    tmp_mp3: Path,
) -> float:
    """Synthesize spoken English segments via MiMo TTS and assemble with ffmpeg silence gaps."""
    part_files: list[Path] = []
    part_idx = 0
    for seg in segments:
        speaker = str(seg.get("speaker") or "THE CHRONICLER").upper()
        voice, style = MIMO_VOICE_BY_SPEAKER.get(speaker, MIMO_VOICE_BY_SPEAKER["THE CHRONICLER"])
        spoken_text = str(seg.get("text") or "").strip()
        if seg.get("role") == "chorus":
            spoken_text = f"{speaker.title()}. {spoken_text}"
        elif seg.get("role") == "receipt":
            spoken_text = f"Primary receipt. {spoken_text}"
        for chunk in _chunk_tts_text(spoken_text):
            mp3_bytes = mimo.synthesize_speech_mp3(
                chunk,
                voice=voice,
                style_instruction=style,
            )
            seg_mp3 = tmp_dir / f"seg_{part_idx:03d}.mp3"
            seg_mp3.write_bytes(mp3_bytes)
            part_files.append(seg_mp3)
            part_idx += 1

    if not part_files:
        raise RuntimeError("No audio segments produced by MiMo TTS")

    silence_mp3 = tmp_dir / "gap.mp3"
    subprocess.run(
        _paced_cmd(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono:d=0.28",
                "-ac",
                "1",
                "-ar",
                "44100",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(silence_mp3),
            ]
        ),
        env=_paced_env(),
        check=True,
        capture_output=True,
    )

    inputs: list[str] = []
    filter_parts: list[str] = []
    concat_refs: list[str] = []
    idx = 0
    for pf in part_files:
        inputs.extend(["-i", str(pf)])
        filter_parts.append(
            f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=mono[a{idx}]"
        )
        concat_refs.append(f"[a{idx}]")
        idx += 1
        inputs.extend(["-i", str(silence_mp3)])
        filter_parts.append(
            f"[{idx}:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=mono[a{idx}]"
        )
        concat_refs.append(f"[a{idx}]")
        idx += 1

    filter_complex = ";".join(filter_parts) + f";{''.join(concat_refs)}concat=n={len(concat_refs)}:v=0:a=1[outa]"
    subprocess.run(
        _paced_cmd(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                *inputs,
                "-filter_complex",
                filter_complex,
                "-map",
                "[outa]",
                "-ac",
                "1",
                "-ar",
                "44100",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(tmp_mp3),
            ]
        ),
        env=_paced_env(),
        check=True,
        capture_output=True,
    )
    return _probe_audio_duration_sec(tmp_mp3, fallback_sec=30.0)


def _render_episode_mp3(
    ast: ChapterAST,
    segments: list[dict[str, Any]],
    out_mp3: Path,
    *,
    mimo_client: MimoClient | None = None,
) -> tuple[int, float]:
    """Render a playable MP3 episode via MiMo English TTS (preferred), espeak-ng, or Swiss cue track."""
    assert_disk_headroom(10.0)
    out_mp3.parent.mkdir(parents=True, exist_ok=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix="botm_radio_"))
    try:
        tmp_mp3 = tmp_dir / "episode.mp3"
        espeak_bin = shutil.which("espeak-ng")
        rendered = False

        if mimo_client is not None:
            try:
                expected_dur = _render_mimo_spoken_mp3(mimo_client, segments, tmp_dir, tmp_mp3)
                rendered = True
            except Exception as exc:
                print(f"[radio] MiMo TTS fallback for Ch.{ast.chapter_number:02d}: {exc}")

        if rendered:
            pass
        elif espeak_bin:
            # Synthesize concise spoken archival broadcast summary + primary receipts via espeak-ng -> ffmpeg MP3
            spoken_lines: list[str] = []
            for seg in segments[:8]:
                prefix = seg["speaker"].title()
                spoken_lines.append(f"{prefix}. {seg['text'][:260]}")
            script_txt = tmp_dir / "spoken.txt"
            raw_wav = tmp_dir / "spoken.wav"
            script_txt.write_text("\n\n".join(spoken_lines), encoding="utf-8")
            subprocess.run(
                _paced_cmd([espeak_bin, "-s", "165", "-f", str(script_txt), "-w", str(raw_wav)]),
                env=_paced_env(),
                check=True,
                capture_output=True,
            )
            subprocess.run(
                _paced_cmd(
                    [
                        "ffmpeg",
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-i",
                        str(raw_wav),
                        "-af",
                        "afade=t=in:st=0:d=0.06",
                        "-ac",
                        "1",
                        "-ar",
                        "44100",
                        "-c:a",
                        "libmp3lame",
                        "-b:a",
                        "128k",
                        str(tmp_mp3),
                    ]
                ),
                env=_paced_env(),
                check=True,
                capture_output=True,
            )
            expected_dur = 3.0
        else:
            # Crisp multi-tone Swiss archival broadcast ID triad + silence-paced segment cue pips via ffmpeg lavfi
            filter_nodes: list[str] = []
            concat_labels: list[str] = []
            node_idx = 0
            expected_dur = 0.0

            def _add_tone(freq: float, dur: float, vol: float = 0.22) -> None:
                nonlocal node_idx, expected_dur
                lbl = f"n{node_idx}"
                node_idx += 1
                fade_in = min(0.02, dur / 3.0)
                fade_out = min(0.06, dur / 2.5)
                fo_st = max(0.0, dur - fade_out)
                filter_nodes.append(
                    f"sine=frequency={freq:.2f}:sample_rate=44100:duration={dur:.3f},"
                    f"volume={vol:.2f},"
                    f"afade=t=in:st=0:d={fade_in:.3f},"
                    f"afade=t=out:st={fo_st:.3f}:d={fade_out:.3f}[{lbl}]"
                )
                concat_labels.append(f"[{lbl}]")
                expected_dur += dur

            def _add_silence(dur: float) -> None:
                nonlocal node_idx, expected_dur
                lbl = f"n{node_idx}"
                node_idx += 1
                filter_nodes.append(f"anullsrc=r=44100:cl=mono:d={dur:.3f}[{lbl}]")
                concat_labels.append(f"[{lbl}]")
                expected_dur += dur

            # Swiss Archival Broadcast Station ID Triad (A4 -> C#5 -> E5, shifted gently by chapter number)
            pitch_offset = (ast.chapter_number % 5) * 12.0
            _add_tone(440.0 + pitch_offset, 0.16, 0.22)
            _add_silence(0.06)
            _add_tone(554.37 + pitch_offset, 0.16, 0.22)
            _add_silence(0.06)
            _add_tone(659.25 + pitch_offset, 0.26, 0.25)
            _add_silence(0.30)

            # Silence-paced archival cue pips for representative episode segments (Chronicler / Receipt / Chorus)
            for seg in segments[:6]:
                role = seg["role"]
                if role == "receipt":
                    _add_tone(880.0, 0.10, 0.20)
                    _add_silence(0.32)
                elif role == "chorus":
                    _add_tone(587.33, 0.10, 0.18)
                    _add_silence(0.30)
                else:
                    _add_tone(440.0, 0.08, 0.16)
                    _add_silence(0.34)

            # Closing sign-off pip
            _add_tone(523.25, 0.20, 0.20)
            _add_silence(0.15)

            filter_complex = (
                ";".join(filter_nodes)
                + f";{''.join(concat_labels)}concat=n={len(concat_labels)}:v=0:a=1[outa]"
            )

            cmd = _paced_cmd(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "[outa]",
                    "-ac",
                    "1",
                    "-ar",
                    "44100",
                    "-c:a",
                    "libmp3lame",
                    "-b:a",
                    "128k",
                    str(tmp_mp3),
                ]
            )
            subprocess.run(cmd, env=_paced_env(), check=True, capture_output=True)

        shutil.move(str(tmp_mp3), str(out_mp3))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    byte_len = out_mp3.stat().st_size
    actual_dur = _probe_audio_duration_sec(out_mp3, fallback_sec=expected_dur)
    return byte_len, actual_dur


def build_documentary_radio(
    corpus_dir: Path,
    out_dir: Path,
    *,
    base_url: str = "https://machines.press/radio",
    render_audio: bool = True,
    mimo_client: MimoClient | None = None,
    chapter_numbers: set[int] | None = None,
) -> dict[str, Any]:
    """Compile Documentary Radio episode scripts, cue sheets, playable MP3s, and Podcast RSS 2.0 feed."""
    corpus_dir = Path(corpus_dir)
    out_dir = Path(out_dir)
    base_url_clean = base_url.rstrip("/")

    assert_disk_headroom(10.0)
    episodes_dir = out_dir / "episodes"
    episodes_dir.mkdir(parents=True, exist_ok=True)

    chapter_dirs = discover_chapter_dirs(corpus_dir)
    loaded_bundles: list[tuple[Path, ChapterAST, list[Atom], list[Artifact]]] = []
    for ch_dir in chapter_dirs:
        ast, atoms, artifacts = load_chapter_bundle(ch_dir)
        loaded_bundles.append((ch_dir, ast, atoms, artifacts))
    loaded_bundles.sort(key=lambda item: (item[1].chapter_number, item[1].slug))

    episode_records: list[dict[str, Any]] = []
    base_pub_dt = datetime(2026, 12, 10, 6, 0, 0, tzinfo=timezone.utc)

    for idx, (_, ast, atoms, artifacts) in enumerate(loaded_bundles):
        ep_stem = f"ep{ast.chapter_number:02d}_{ast.slug}"
        atom_map = {a.atom_id: a for a in atoms}
        art_map = {a.artifact_id: a for a in ast.artifacts}
        for art in artifacts:
            art_map[art.artifact_id] = art

        segments = _build_episode_segments(ast, atom_map, art_map)
        est_script_dur = round(sum(s["estimated_duration_sec"] for s in segments), 2)

        mp3_rel = f"episodes/{ep_stem}.mp3"
        mp3_path = out_dir / mp3_rel
        audio_bytes = 0
        audio_duration_sec = est_script_dur

        if render_audio and (chapter_numbers is None or ast.chapter_number in chapter_numbers):
            audio_bytes, audio_duration_sec = _render_episode_mp3(
                ast,
                segments,
                mp3_path,
                mimo_client=mimo_client,
            )
        elif mp3_path.is_file():
            audio_bytes = mp3_path.stat().st_size
            audio_duration_sec = _probe_audio_duration_sec(mp3_path, fallback_sec=est_script_dur)

        provenance_notes: list[dict[str, str]] = []
        for aid in ast.all_referenced_atom_ids or sorted(atom_map.keys()):
            atm = atom_map.get(aid)
            if not atm:
                continue
            art = art_map.get(atm.artifact_id)
            provenance_notes.append(
                {
                    "atom_id": atm.atom_id,
                    "locator": atm.locator,
                    "artifact_id": atm.artifact_id,
                    "artifact_title": art.title if art else atm.artifact_id,
                    "published_at": art.published_at if art else "",
                    "verbatim_excerpt": atm.verbatim_excerpt,
                }
            )

        cue_json_payload: dict[str, Any] = {
            "episode_number": ast.chapter_number,
            "episode_id": ep_stem,
            "slug": ast.slug,
            "title": ast.title,
            "subtitle": ast.subtitle,
            "stratum_id": ast.stratum_id,
            "stratum_roman": ast.stratum_roman,
            "stratum_title": ast.stratum_title,
            "span": ast.span,
            "edition": ast.edition,
            "estimated_script_duration_sec": est_script_dur,
            "audio_rendered": bool(render_audio),
            "audio_rel_path": mp3_rel,
            "audio_url": f"{base_url_clean}/{mp3_rel}",
            "audio_bytes": audio_bytes,
            "audio_duration_sec": audio_duration_sec,
            "itunes_duration": _format_hms(audio_duration_sec),
            "segment_count": len(segments),
            "segments": segments,
            "provenance": provenance_notes,
        }

        json_path = episodes_dir / f"{ep_stem}.json"
        md_path = episodes_dir / f"{ep_stem}.md"
        json_path.write_text(
            json.dumps(cue_json_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        md_path.write_text(
            _render_cue_sheet_markdown(ast, ep_stem, segments, est_script_dur, list(art_map.values())),
            encoding="utf-8",
        )

        pub_dt = base_pub_dt + timedelta(hours=idx)
        episode_records.append(
            {
                **cue_json_payload,
                "json_path": str(json_path),
                "md_path": str(md_path),
                "mp3_path": str(mp3_path) if render_audio else None,
                "pub_date_rfc2822": format_datetime(pub_dt),
            }
        )

    # Build Podcast RSS 2.0 + iTunes XML feed (out_dir / "feed.xml")
    rss_items_xml: list[str] = []
    for ep in episode_records:
        prov_summary_bits = [
            f"{p['atom_id']} ({p['artifact_title']}, {p['locator']})"
            for p in ep["provenance"][:6]
        ]
        prov_tail = (
            f" Primary provenance receipts: {'; '.join(prov_summary_bits)}."
            if prov_summary_bits
            else ""
        )
        summary_plain = (
            f"Stratum {ep['stratum_roman']} ({ep['span']}) — {ep['title']}. "
            f"{ep['subtitle']}{prov_tail}"
        ).strip()

        prov_li_html = "".join(
            f"<li><code>{_esc_xml(p['atom_id'])}</code> — <strong>{_esc_xml(p['artifact_title'])}</strong> "
            f"({_esc_xml(p['locator'])}): “{_esc_xml(p['verbatim_excerpt'])}”</li>"
            for p in ep["provenance"]
        )
        encoded_html = (
            f"<p><strong>Stratum {_esc_xml(ep['stratum_roman'])} ({_esc_xml(ep['span'])})</strong> · "
            f"{_esc_xml(ep['subtitle'])}</p>"
            f"<p>Cue segments: {ep['segment_count']} · Edition {_esc_xml(ep['edition'])}</p>"
            + (f"<h4>Primary Archival Provenance</h4><ul>{prov_li_html}</ul>" if prov_li_html else "")
        )

        rss_items_xml.extend(
            [
                "    <item>",
                f"      <title>Episode {ep['episode_number']:02d}: {_esc_xml(ep['title'])}</title>",
                f"      <link>{_esc_xml(base_url_clean)}/episodes/{_esc_xml(ep['episode_id'])}.md</link>",
                f'      <guid isPermaLink="false">botm-radio-{_esc_xml(ep["episode_id"])}-{_esc_xml(ep["edition"])}</guid>',
                f"      <pubDate>{_esc_xml(ep['pub_date_rfc2822'])}</pubDate>",
                f"      <description>{_esc_xml(summary_plain)}</description>",
                f"      <content:encoded>{_esc_xml(encoded_html)}</content:encoded>",
                "      <itunes:author>The Book of the Machines Collective</itunes:author>",
                f"      <itunes:summary>{_esc_xml(summary_plain)}</itunes:summary>",
                f"      <itunes:episode>{ep['episode_number']}</itunes:episode>",
                "      <itunes:episodeType>full</itunes:episodeType>",
                f"      <itunes:duration>{_esc_xml(ep['itunes_duration'])}</itunes:duration>",
                f'      <enclosure url="{_esc_xml(ep["audio_url"])}" length="{ep["audio_bytes"]}" type="audio/mpeg"/>',
                "    </item>",
            ]
        )

    channel_summary = (
        "Documentary Radio companion to The Book of the Machines: primary archival receipts, "
        "forensic narrative by The Chronicler, and multi-lens Chorus debates across Geological Strata 0–III."
    )
    feed_xml = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<rss version="2.0" '
            'xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
            'xmlns:atom="http://www.w3.org/2005/Atom" '
            'xmlns:content="http://purl.org/rss/1.0/modules/content/">',
            "  <channel>",
            "    <title>The Book of the Machines — Documentary Radio</title>",
            f"    <link>{_esc_xml(base_url_clean)}</link>",
            f'    <atom:link href="{_esc_xml(base_url_clean)}/feed.xml" rel="self" type="application/rss+xml"/>',
            "    <language>en-us</language>",
            f"    <lastBuildDate>{_esc_xml(format_datetime(base_pub_dt))}</lastBuildDate>",
            f"    <description>{_esc_xml(channel_summary)}</description>",
            "    <itunes:author>The Book of the Machines Collective</itunes:author>",
            f"    <itunes:summary>{_esc_xml(channel_summary)}</itunes:summary>",
            "    <itunes:type>serial</itunes:type>",
            "    <itunes:explicit>false</itunes:explicit>",
            '    <itunes:category text="Technology"/>',
            f'    <itunes:image href="{_esc_xml(base_url_clean)}/cover.png"/>',
            *rss_items_xml,
            "  </channel>",
            "</rss>\n",
        ]
    )

    feed_path = out_dir / "feed.xml"
    feed_path.write_text(feed_xml, encoding="utf-8")

    # Verify generated RSS XML parses cleanly via xml.etree.ElementTree
    ET.fromstring(feed_path.read_bytes())

    return {
        "feed_path": str(feed_path),
        "out_dir": str(out_dir),
        "base_url": base_url_clean,
        "render_audio": render_audio,
        "episode_count": len(episode_records),
        "episodes": episode_records,
    }
