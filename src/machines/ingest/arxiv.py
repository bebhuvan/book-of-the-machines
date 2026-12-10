"""ArXiv Atom XML fetcher, 180-DPI PDF page vision renderer, and short-hash Atom miner."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import httpx
from pypdf import PdfReader

from machines.clients.ember import EmberClient
from machines.config import ROOT_DIR, Settings, assert_disk_headroom
from machines.schema import Artifact, Atom, make_short_id

ARXIV_API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "BookOfTheMachines/0.1 (+https://machines.press; archival-monograph)"

ROLE_AFFINITIES = (
    "spine",
    "systems_builder",
    "long_duree_historian",
    "ethnographer",
    "adversarial_auditor",
)

ATOM_TYPES = (
    "claim",
    "verbatim_quote",
    "metric",
    "prediction",
    "coinage",
    "artifact_detail",
    "cultural_signal",
)

ATOM_MINING_RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "mined_primary_atoms",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "atoms": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "atom_type": {"type": "string", "enum": list(ATOM_TYPES)},
                            "locator": {"type": "string"},
                            "verbatim_excerpt": {"type": "string"},
                            "summary": {"type": "string"},
                            "entities": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                            "role_affinity": {
                                "type": "string",
                                "enum": list(ROLE_AFFINITIES),
                            },
                            "target_date": {"type": ["string", "null"]},
                            "falsifiable_condition": {"type": ["string", "null"]},
                        },
                        "required": [
                            "atom_type",
                            "locator",
                            "verbatim_excerpt",
                            "summary",
                            "entities",
                            "role_affinity",
                            "target_date",
                            "falsifiable_condition",
                        ],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["atoms"],
            "additionalProperties": False,
        },
    },
}

ARXIV_MINER_SYSTEM_PROMPT = """You are the Primary Forensic Miner for *The Book of the Machines*, an archival monograph on the history of artificial intelligence.

Extract high-signal primary Atoms strictly supported by the provided ArXiv text and rendered 180-DPI page images:
- Record exact locators (e.g. "arXiv:2501.12948, p. 4, Fig. 1(a)" or "arXiv:1706.03762, p. 1, Abstract").
- Capture verbatim excerpts or exact numerical axis/table readings without invention; if a chart or value is unreadable or absent, never guess from prior memory.
- Partition extracted atoms across `role_affinity`:
  - `spine`: central historical breakthrough, key quantitative outcome, dated milestone.
  - `systems_builder`: architecture, hyperparameters, compute/memory mechanism, scaling bottleneck.
  - `long_duree_historian`: lineage, overturned orthodoxy, economic or institutional shift.
  - `ethnographer`: human interface behavior, practitioner usage, lived Friction or cultural signal.
  - `adversarial_auditor`: failure modes, ablations that broke, contamination, narrow constraints, caveats.
- For dated forecasts, set `atom_type` to `prediction` and populate `target_date` and `falsifiable_condition`; otherwise set both to `null`.
"""


def run_paced_subprocess(cmd: list[str], *, timeout: float = 180.0) -> subprocess.CompletedProcess[str]:
    """Execute a local media utility gently (`OMP_NUM_THREADS=2 nice -n 10 ...`)."""
    env = dict(os.environ)
    env["OMP_NUM_THREADS"] = "2"
    full_cmd = ["nice", "-n", "10", *cmd] if shutil.which("nice") else list(cmd)
    return subprocess.run(
        full_cmd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=True,
    )


def _collapse_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _clean_arxiv_id(raw_id: str) -> tuple[str, str]:
    """Return (versioned_id, base_id) from a raw ArXiv URL or identifier."""
    s = raw_id.strip()
    s = re.sub(r"^https?://(?:export\.)?arxiv\.org/(?:abs|pdf)/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^arxiv:", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\.pdf$", "", s, flags=re.IGNORECASE).strip("/")
    base_id = re.sub(r"v\d+$", "", s)
    return s, base_id


def parse_arxiv_atom_xml(
    xml_text: str,
    *,
    source_id: str = "arxiv_ai_cl_lg",
) -> list[dict[str, Any]]:
    """Parse ArXiv Atom 1.0 XML feed into structured metadata + Artifact records."""
    root = ET.fromstring(xml_text)
    ns = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

    entries = root.findall("atom:entry", ns) or root.findall("entry")
    parsed: list[dict[str, Any]] = []

    for entry in entries:
        def _find_text(tag: str) -> str:
            el = entry.find(f"atom:{tag}", ns)
            if el is None:
                el = entry.find(tag)
            return (el.text or "") if el is not None else ""

        raw_id = _collapse_ws(_find_text("id"))
        title = _collapse_ws(_find_text("title"))
        summary = _collapse_ws(_find_text("summary"))
        published_raw = _collapse_ws(_find_text("published"))
        updated_raw = _collapse_ws(_find_text("updated"))

        if not raw_id or (title.lower() == "error" and "arxiv.org/api/errors" in raw_id):
            continue

        versioned_id, base_id = _clean_arxiv_id(raw_id)
        published_at = published_raw[:10] if len(published_raw) >= 10 else published_raw

        author_els = entry.findall("atom:author", ns) or entry.findall("author")
        authors: list[str] = []
        for a_el in author_els:
            n_el = a_el.find("atom:name", ns)
            if n_el is None:
                n_el = a_el.find("name")
            if n_el is not None and (n_el.text or "").strip():
                authors.append(_collapse_ws(n_el.text or ""))

        cat_els = entry.findall("atom:category", ns) or entry.findall("category")
        categories = [
            c.attrib["term"] for c in cat_els if c.attrib.get("term")
        ]

        link_els = entry.findall("atom:link", ns) or entry.findall("link")
        pdf_url = ""
        canonical_url = f"https://arxiv.org/abs/{base_id}"
        for l_el in link_els:
            href = l_el.attrib.get("href", "").strip()
            l_title = l_el.attrib.get("title", "").lower()
            l_type = l_el.attrib.get("type", "").lower()
            l_rel = l_el.attrib.get("rel", "").lower()
            if href and (l_title == "pdf" or l_type == "application/pdf"):
                pdf_url = href.replace("http://", "https://")
            elif href and l_rel == "alternate" and "/abs/" in href:
                canonical_url = href.replace("http://", "https://")

        if not pdf_url:
            pdf_url = f"https://arxiv.org/pdf/{versioned_id}.pdf"

        meta_sha = hashlib.sha256(
            f"arxiv:{versioned_id}|{title}|{summary}".encode("utf-8")
        ).hexdigest()

        artifact = Artifact(
            artifact_id=make_short_id("art", f"arxiv:{base_id}"),
            source_id=source_id,
            title=title,
            canonical_url=canonical_url,
            published_at=published_at,
            media_type="pdf",
            content_sha256=meta_sha,
            authors=authors,
        )
        parsed.append(
            {
                "arxiv_id": versioned_id,
                "base_id": base_id,
                "title": title,
                "summary": summary,
                "published_at": published_at,
                "updated_at": updated_raw,
                "authors": authors,
                "categories": categories,
                "canonical_url": canonical_url,
                "pdf_url": pdf_url,
                "artifact": artifact,
            }
        )
    return parsed


def query_arxiv_api(
    *,
    arxiv_ids: list[str] | None = None,
    search_query: str | None = None,
    max_results: int = 10,
    start: int = 0,
    source_id: str = "arxiv_ai_cl_lg",
    api_url: str = ARXIV_API_URL,
    timeout: float = 45.0,
) -> list[dict[str, Any]]:
    """Query export.arxiv.org/api/query by ID list or search query."""
    if not arxiv_ids and not search_query:
        raise ValueError("Provide at least one of `arxiv_ids` or `search_query`.")

    params: dict[str, Any] = {
        "start": start,
        "max_results": max_results,
    }
    if arxiv_ids:
        cleaned_ids = [_clean_arxiv_id(x)[0] for x in arxiv_ids if x.strip()]
        params["id_list"] = ",".join(cleaned_ids)
    if search_query:
        params["search_query"] = search_query
        params["sortBy"] = "submittedDate"
        params["sortOrder"] = "descending"

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True) as client:
        resp = client.get(api_url, params=params)
        resp.raise_for_status()
        return parse_arxiv_atom_xml(resp.text, source_id=source_id)


def extract_pdf_pages_text(pdf_path: Path, *, max_pages: int = 30) -> list[tuple[int, str]]:
    """Extract (1-based page number, page text) tuples via pypdf."""
    reader = PdfReader(str(pdf_path))
    out: list[tuple[int, str]] = []
    limit = min(len(reader.pages), max_pages)
    for idx in range(limit):
        txt = reader.pages[idx].extract_text() or ""
        out.append((idx + 1, txt.strip()))
    return out


def select_high_signal_pdf_pages(
    pages_text: list[tuple[int, str]],
    *,
    min_pages: int = 3,
    max_pages: int = 5,
) -> list[int]:
    """Select 3–5 highest-signal pages (page 1 + figure/table/results pages) in ascending order."""
    if not pages_text:
        return []
    total = len(pages_text)
    if total <= max_pages:
        return [p for p, _ in pages_text]

    selected = {pages_text[0][0]}
    scored: list[tuple[float, int]] = []
    for page_num, txt in pages_text[1:]:
        low = txt.lower()
        score = 0.0
        score += 3.0 * len(re.findall(r"\b(?:figure|fig\.)\s*\d+", low))
        score += 2.5 * len(re.findall(r"\btable\s*\d+", low))
        score += 1.5 * len(re.findall(r"\b(?:accuracy|pass@1|ablation|benchmark|loss|tokens)\b", low))
        score += 0.4 * min(10, len(re.findall(r"\d+\.\d+%", txt)))
        if page_num <= 6:
            score += 1.0
        scored.append((score, page_num))

    scored.sort(key=lambda item: (-item[0], item[1]))
    target_count = max(min_pages, min(max_pages, 4))
    for _, pnum in scored:
        if len(selected) >= target_count:
            break
        selected.add(pnum)
    return sorted(selected)


def render_pdf_pages_png(
    pdf_path: Path,
    out_dir: Path,
    pages: list[int],
    *,
    dpi: int = 180,
) -> list[Path]:
    """Render selected 1-based PDF pages at 180 DPI PNG via paced `pdftoppm -png -r 180`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[Path] = []
    for page_num in sorted(set(pages)):
        prefix = out_dir / f"p{page_num:03d}"
        run_paced_subprocess(
            [
                "pdftoppm",
                "-png",
                "-r",
                str(dpi),
                "-f",
                str(page_num),
                "-l",
                str(page_num),
                str(pdf_path),
                str(prefix),
            ]
        )
        matches = sorted(out_dir.glob(f"p{page_num:03d}*.png"))
        rendered.extend(matches)
    return rendered


def _rows_to_atoms(artifact_id: str, raw_atoms: list[dict[str, Any]], default_locator: str) -> list[Atom]:
    out: list[Atom] = []
    seen_ids: set[str] = set()
    for idx, row in enumerate(raw_atoms):
        excerpt = _collapse_ws(str(row.get("verbatim_excerpt") or ""))
        summary = _collapse_ws(str(row.get("summary") or ""))
        if not excerpt and not summary:
            continue
        if not excerpt:
            excerpt = summary
        if not summary:
            summary = excerpt
        role = str(row.get("role_affinity") or ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)])
        if role not in ROLE_AFFINITIES:
            role = "spine"
        atype = str(row.get("atom_type") or "claim")
        if atype not in ATOM_TYPES:
            atype = "claim"
        atom = Atom.create(
            artifact_id=artifact_id,
            atom_type=atype,
            locator=_collapse_ws(str(row.get("locator") or default_locator)),
            verbatim_excerpt=excerpt,
            summary=summary,
            entities=[str(e) for e in (row.get("entities") or []) if str(e).strip()],
            role_affinity=role,
            target_date=row.get("target_date") or None,
            falsifiable_condition=row.get("falsifiable_condition") or None,
        )
        if atom.atom_id not in seen_ids:
            seen_ids.add(atom.atom_id)
            out.append(atom)
    return out


def ingest_arxiv_papers(
    ember: EmberClient | None,
    *,
    arxiv_ids: list[str] | None = None,
    search_query: str | None = None,
    max_results: int = 5,
    download_pdf: bool = True,
    scratch_dir: Path | None = None,
    source_id: str = "arxiv_ai_cl_lg",
    seen_sha256: set[str] | None = None,
    min_free_gb: float = 10.0,
    prompt_cache_key: str = "botm-arxiv-mine-v1",
) -> tuple[list[Artifact], list[Atom]]:
    """Fetch ArXiv metadata (and optionally 180-DPI PDF page PNGs), mining short-hash Atoms."""
    base_scratch = scratch_dir or (ROOT_DIR / "scratch")
    assert_disk_headroom(min_free_gb, base_scratch)

    entries = query_arxiv_api(
        arxiv_ids=arxiv_ids,
        search_query=search_query,
        max_results=max_results,
        source_id=source_id,
    )

    known_hashes = set(seen_sha256 or set())
    artifacts: list[Artifact] = []
    all_atoms: list[Atom] = []

    base_scratch.mkdir(parents=True, exist_ok=True)
    job_dir = base_scratch / f"arxiv_{uuid.uuid4().hex[:10]}"
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=90.0, follow_redirects=True) as http:
            for idx, entry in enumerate(entries):
                art: Artifact = entry["artifact"]
                arxiv_id: str = entry["arxiv_id"]
                paper_dir = job_dir / f"paper_{idx:02d}"
                paper_dir.mkdir(parents=True, exist_ok=True)
                try:
                    pages_text: list[tuple[int, str]] = []
                    png_paths: list[Path] = []

                    if download_pdf and entry.get("pdf_url"):
                        assert_disk_headroom(min_free_gb, base_scratch)
                        pdf_resp = http.get(entry["pdf_url"])
                        pdf_resp.raise_for_status()
                        pdf_bytes = pdf_resp.content
                        art.content_sha256 = hashlib.sha256(pdf_bytes).hexdigest()
                        if art.content_sha256 in known_hashes:
                            continue
                        pdf_path = paper_dir / f"{entry['base_id'].replace('/', '_')}.pdf"
                        pdf_path.write_bytes(pdf_bytes)
                        pages_text = extract_pdf_pages_text(pdf_path, max_pages=25)
                        chosen_pages = select_high_signal_pdf_pages(pages_text, min_pages=3, max_pages=5)
                        if ember is not None and chosen_pages and shutil.which("pdftoppm"):
                            png_paths = render_pdf_pages_png(
                                pdf_path,
                                paper_dir / "pages",
                                chosen_pages,
                                dpi=180,
                            )
                    else:
                        if art.content_sha256 in known_hashes:
                            continue

                    known_hashes.add(art.content_sha256)
                    artifacts.append(art)

                    if ember is None:
                        if entry["summary"]:
                            all_atoms.append(
                                Atom.create(
                                    artifact_id=art.artifact_id,
                                    atom_type="claim",
                                    locator=f"arXiv:{arxiv_id}, Abstract",
                                    verbatim_excerpt=entry["summary"][:450],
                                    summary=f"{art.title}: {entry['summary'][:260]}",
                                    entities=art.authors[:4],
                                    role_affinity="spine",
                                )
                            )
                        continue

                    text_snippets: list[str] = [
                        f"Paper: {art.title} (arXiv:{arxiv_id}, Published: {art.published_at})",
                        f"Authors: {', '.join(art.authors)}",
                        f"Abstract: {entry['summary']}",
                    ]
                    if pages_text:
                        chosen_set = set(select_high_signal_pdf_pages(pages_text, min_pages=3, max_pages=5))
                        for pnum, ptxt in pages_text:
                            if pnum in chosen_set and ptxt:
                                text_snippets.append(f"--- PAGE {pnum} TEXT ---\n{ptxt[:3200]}")

                    user_prompt = (
                        "\n\n".join(text_snippets)
                        + "\n\nExtract 5–8 high-signal primary Atoms across `spine` and the four orthogonal lenses "
                        "(`systems_builder`, `long_duree_historian`, `ethnographer`, `adversarial_auditor`)."
                    )

                    if png_paths:
                        res = ember.mine_pdf_images(
                            png_paths=png_paths[:5],
                            system_prompt=ARXIV_MINER_SYSTEM_PROMPT,
                            user_prompt=user_prompt,
                            reasoning_effort="low",
                            response_format=ATOM_MINING_RESPONSE_FORMAT,
                            prompt_cache_key=prompt_cache_key,
                        )
                    else:
                        res = ember.chat(
                            messages=[
                                {"role": "system", "content": ARXIV_MINER_SYSTEM_PROMPT},
                                {"role": "user", "content": user_prompt},
                            ],
                            reasoning_effort="low",
                            response_format=ATOM_MINING_RESPONSE_FORMAT,
                            prompt_cache_key=prompt_cache_key,
                        )

                    payload = json.loads(res.text)
                    mined = _rows_to_atoms(
                        art.artifact_id,
                        payload.get("atoms") or [],
                        default_locator=f"arXiv:{arxiv_id}",
                    )
                    all_atoms.extend(mined)
                finally:
                    shutil.rmtree(paper_dir, ignore_errors=True)
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)

    return artifacts, all_atoms
