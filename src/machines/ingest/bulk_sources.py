"""Industrial-scale parallel open-data & Substack archive ingestion with SubQ Snap relevance gating."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from machines.clients.ember import EmberClient
from machines.clients.subq import SubQClient
from machines.config import assert_disk_headroom
from machines.ingest.arxiv import USER_AGENT
from machines.ingest.web_archival import (
    _normalize_date_iso,
    fetch_archival_web_text,
    mine_atoms_from_text,
    strip_html_clean,
)
from machines.schema import Artifact, Atom, make_short_id


def _snap_is_relevant(subq: SubQClient | None, title: str, snippet: str) -> bool:
    """Use SubQ Snap 1.3 (1,200 RPM free) as an upstream signal gate before mining."""
    if subq is None:
        return True
    try:
        ans = subq.decide(
            state={"title": title[:240], "snippet": snippet[:1400]},
            questions={
                "ai_living_history_signal": {
                    "type": "noul",
                    "instructions": (
                        "Is this primary document substantively relevant to the technical, economic, "
                        "social, policy, historical, or cultural evolution of artificial intelligence?"
                    ),
                    "criteria": {
                        "true": "Contains empirical AI research, economics/labor/survey data, policy/legal rules, oral history, or substantive AI analysis",
                        "false": "Unrelated topic, empty stub, or pure promotional fluff with zero factual substance",
                    },
                }
            },
        )
        return float(ans["ai_living_history_signal"]["noul"]) >= 0.45
    except Exception:
        return True


def _reconstruct_openalex_abstract(inv_index: dict[str, list[int]] | None) -> str:
    if not isinstance(inv_index, dict) or not inv_index:
        return ""
    max_pos = 0
    for positions in inv_index.values():
        if positions:
            max_pos = max(max_pos, max(positions))
    words = [""] * (max_pos + 1)
    for token, positions in inv_index.items():
        for pos in positions:
            if 0 <= pos < len(words):
                words[pos] = token
    return " ".join(w for w in words if w).strip()


def _mine_items_parallel(
    candidates: list[dict[str, Any]],
    *,
    ember: EmberClient | None,
    subq: SubQClient | None,
    seen_sha256: set[str],
    max_workers: int = 6,
    max_atoms_per_item: int = 5,
    gate_with_snap: bool = True,
    prompt_cache_key: str = "botm-bulk-mine-v2",
) -> tuple[list[Artifact], list[Atom]]:
    """Filter via Snap and mine primary Atoms across bounded parallel workers."""
    filtered: list[dict[str, Any]] = []
    seen_batch: set[str] = set()
    for item in candidates:
        art: Artifact = item["artifact"]
        if art.content_sha256 in seen_sha256 or art.content_sha256 in seen_batch:
            continue
        if not item.get("text", "").strip():
            continue
        seen_batch.add(art.content_sha256)
        filtered.append(item)

    if not filtered:
        return [], []

    def _process_one(item: dict[str, Any]) -> tuple[Artifact, list[Atom]] | None:
        art: Artifact = item["artifact"]
        text = str(item["text"])
        if gate_with_snap and not _snap_is_relevant(subq, art.title, text[:1200]):
            return None
        atoms = mine_atoms_from_text(
            ember,
            art,
            text,
            max_atoms=max_atoms_per_item,
            prompt_cache_key=prompt_cache_key,
        )
        return art, atoms

    out_arts: list[Artifact] = []
    out_atoms: list[Atom] = []
    workers = max(1, min(max_workers, len(filtered)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_process_one, it) for it in filtered]
        for fut in as_completed(futures):
            res = fut.result()
            if res is None:
                continue
            art, atoms = res
            out_arts.append(art)
            out_atoms.extend(atoms)

    return out_arts, out_atoms


def ingest_substack_archive(
    source_cfg: dict[str, Any],
    *,
    ember: EmberClient | None,
    subq: SubQClient | None = None,
    scratch_dir: Path | None = None,
    cursor_state: str | None = None,
    seen_sha256: set[str] | None = None,
    max_items: int = 12,
    max_workers: int = 6,
    min_free_gb: float = 10.0,
) -> tuple[list[Artifact], list[Atom], str | None]:
    """Ingest full free posts from a Substack `/api/v1/archive` endpoint."""
    assert_disk_headroom(min_free_gb, scratch_dir)
    sid = str(source_cfg["id"])
    raw_uri = str(source_cfg["uri"])
    parsed = urlparse(raw_uri)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    archive_url = raw_uri if "/api/v1/archive" in raw_uri else f"{origin}/api/v1/archive?sort=new&limit={max_items}"
    seen = seen_sha256 if seen_sha256 is not None else set()

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30.0, follow_redirects=True) as client:
        resp = client.get(archive_url)
        resp.raise_for_status()
        raw_payload = resp.json()

    posts = raw_payload.get("posts") if isinstance(raw_payload, dict) else raw_payload
    if not isinstance(posts, list):
        return [], [], cursor_state

    candidates: list[dict[str, Any]] = []
    latest_cursor = cursor_state

    def _fetch_post(post: dict[str, Any]) -> dict[str, Any] | None:
        title = re.sub(r"\s+", " ", str(post.get("title") or "")).strip()
        url = str(post.get("canonical_url") or "").strip()
        if not url:
            slug = str(post.get("slug") or "").strip()
            if slug:
                url = f"{origin}/p/{slug}"
        if not url or not title:
            return None
        pub = _normalize_date_iso(str(post.get("post_date") or ""))
        ckey = f"{pub}|{url}"
        if cursor_state and ckey <= cursor_state:
            return None
        authors = [
            str(b.get("name") or "").strip()
            for b in (post.get("publishedBylines") or [])
            if isinstance(b, dict) and str(b.get("name") or "").strip()
        ]
        subtitle = str(post.get("subtitle") or "").strip()
        body_html = str(post.get("body_html") or post.get("truncated_body_text") or "").strip()
        body_text = strip_html_clean(body_html)
        if len(body_text) < 400:
            try:
                fetched_art, clean_text = fetch_archival_web_text(
                    url,
                    source_id=sid,
                    title=title,
                    published_at=pub,
                    authors=authors,
                    scratch_dir=scratch_dir,
                    min_free_gb=min_free_gb,
                )
                return {
                    "artifact": fetched_art,
                    "text": f"{title}\n{subtitle}\n\n{clean_text}".strip(),
                    "cursor_key": ckey,
                }
            except Exception:
                if not body_text and not subtitle:
                    return None
        text = f"{title}\n{subtitle}\n\n{body_text}".strip()
        sha = hashlib.sha256(f"{sid}|{url}|{text[:4000]}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", sid, url, pub),
            source_id=sid,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="post",
            content_sha256=sha,
            authors=authors,
        )
        return {"artifact": art, "text": text, "cursor_key": ckey}

    target_posts = posts[:max_items]
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(target_posts) or 1))) as pool:
        for res in pool.map(_fetch_post, target_posts):
            if res is None:
                continue
            candidates.append(res)
            ckey = res["cursor_key"]
            if latest_cursor is None or ckey > latest_cursor:
                latest_cursor = ckey

    arts, atoms = _mine_items_parallel(
        candidates,
        ember=ember,
        subq=subq,
        seen_sha256=seen,
        max_workers=max_workers,
        gate_with_snap=True,
    )
    return arts, atoms, latest_cursor


def ingest_openalex_works(
    source_cfg: dict[str, Any],
    *,
    ember: EmberClient | None,
    subq: SubQClient | None = None,
    seen_sha256: set[str] | None = None,
    cursor_state: str | None = None,
    max_items: int = 15,
    max_workers: int = 6,
    min_free_gb: float = 10.0,
) -> tuple[list[Artifact], list[Atom], str | None]:
    """Query OpenAlex Works API for high-citation AI, NBER economics, and cybernetics papers."""
    assert_disk_headroom(min_free_gb)
    sid = str(source_cfg["id"])
    uri = str(source_cfg["uri"])
    sep = "&" if "?" in uri else "?"
    req_url = f"{uri}{sep}per-page={min(max_items, 50)}"
    if "mailto=" not in req_url:
        req_url += "&mailto=machines-archive@example.org"
    seen = seen_sha256 if seen_sha256 is not None else set()

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=35.0, follow_redirects=True) as client:
        resp = client.get(req_url)
        resp.raise_for_status()
        works = (resp.json() or {}).get("results") or []

    candidates: list[dict[str, Any]] = []
    latest_cursor = cursor_state
    for w in works[:max_items]:
        title = re.sub(r"\s+", " ", str(w.get("title") or "")).strip()
        oa_id = str(w.get("id") or "").strip()
        doi = str(w.get("doi") or "").strip()
        primary_loc = w.get("primary_location") or {}
        url = str(primary_loc.get("landing_page_url") or doi or oa_id).strip()
        pub = _normalize_date_iso(str(w.get("publication_date") or f"{w.get('publication_year') or '2025'}-01-01"))
        abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
        if not title or len(abstract) < 60:
            continue
        cited_by = int(w.get("cited_by_count") or 0)
        venue = str(((primary_loc.get("source") or {}).get("display_name")) or "").strip()
        authors = [
            str((a.get("author") or {}).get("display_name") or "").strip()
            for a in (w.get("authorships") or [])[:6]
            if isinstance(a, dict)
        ]
        authors = [a for a in authors if a]
        text = (
            f"{title}\nPublished: {pub} | Venue: {venue or 'OpenAlex'} | Citations: {cited_by}\n"
            f"Canonical URL: {url}\n\nAbstract:\n{abstract}"
        ).strip()
        sha = hashlib.sha256(f"openalex:{oa_id}|{title}|{abstract}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", sid, oa_id or title),
            source_id=sid,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="paper",
            content_sha256=sha,
            authors=authors,
        )
        candidates.append({"artifact": art, "text": text, "cursor_key": f"{pub}|{oa_id}"})
        if latest_cursor is None or f"{pub}|{oa_id}" > latest_cursor:
            latest_cursor = f"{pub}|{oa_id}"

    arts, atoms = _mine_items_parallel(
        candidates,
        ember=ember,
        subq=subq,
        seen_sha256=seen,
        max_workers=max_workers,
        gate_with_snap=True,
    )
    return arts, atoms, latest_cursor


def ingest_worldbank_reports(
    source_cfg: dict[str, Any],
    *,
    ember: EmberClient | None,
    subq: SubQClient | None = None,
    seen_sha256: set[str] | None = None,
    cursor_state: str | None = None,
    max_items: int = 12,
    max_workers: int = 6,
    min_free_gb: float = 10.0,
) -> tuple[list[Artifact], list[Atom], str | None]:
    """Query World Bank Documents & Reports v2 JSON API for global AI & development studies."""
    assert_disk_headroom(min_free_gb)
    sid = str(source_cfg["id"])
    uri = str(source_cfg["uri"])
    sep = "&" if "?" in uri else "?"
    req_url = f"{uri}{sep}rows={min(max_items, 40)}"
    seen = seen_sha256 if seen_sha256 is not None else set()

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=35.0, follow_redirects=True) as client:
        resp = client.get(req_url)
        resp.raise_for_status()
        docs = (resp.json() or {}).get("documents") or {}

    candidates: list[dict[str, Any]] = []
    latest_cursor = cursor_state
    for doc_id, doc in list(docs.items()):
        if doc_id == "facets" or not isinstance(doc, dict):
            continue
        title = re.sub(r"\s+", " ", str(doc.get("display_title") or "")).strip()
        url = str(doc.get("url") or "").strip()
        pub = _normalize_date_iso(str(doc.get("docdt") or ""))
        abstract_obj = doc.get("abstracts") or {}
        abstract = (
            str(abstract_obj.get("cdata!") or "")
            if isinstance(abstract_obj, dict)
            else str(abstract_obj or "")
        ).strip()
        if not title or not url:
            continue
        country = str(doc.get("count") or "Global").strip()
        doctype = str(doc.get("docty") or "Report").strip()
        raw_auth = doc.get("authr") or ""
        authors = [a.strip() for a in str(raw_auth).split(";") if a.strip()][:5]
        summary_body = abstract or f"World Bank {doctype} ({country}) released {pub}: {title}."
        text = (
            f"{title}\nDocument Type: {doctype} | Country/Region: {country} | Published: {pub}\n"
            f"Canonical URL: {url}\n\n{summary_body}"
        ).strip()
        sha = hashlib.sha256(f"wb:{doc_id}|{url}|{summary_body}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", sid, str(doc_id), url),
            source_id=sid,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="paper",
            content_sha256=sha,
            authors=authors,
        )
        candidates.append({"artifact": art, "text": text, "cursor_key": f"{pub}|{doc_id}"})
        if latest_cursor is None or f"{pub}|{doc_id}" > latest_cursor:
            latest_cursor = f"{pub}|{doc_id}"
        if len(candidates) >= max_items:
            break

    arts, atoms = _mine_items_parallel(
        candidates,
        ember=ember,
        subq=subq,
        seen_sha256=seen,
        max_workers=max_workers,
        gate_with_snap=True,
    )
    return arts, atoms, latest_cursor


def ingest_federal_register(
    source_cfg: dict[str, Any],
    *,
    ember: EmberClient | None,
    subq: SubQClient | None = None,
    seen_sha256: set[str] | None = None,
    cursor_state: str | None = None,
    max_items: int = 12,
    max_workers: int = 6,
    min_free_gb: float = 10.0,
) -> tuple[list[Artifact], list[Atom], str | None]:
    """Query Federal Register JSON API for primary AI, BIS export control, and energy filings."""
    assert_disk_headroom(min_free_gb)
    sid = str(source_cfg["id"])
    uri = str(source_cfg["uri"])
    sep = "&" if "?" in uri else "?"
    req_url = f"{uri}{sep}per_page={min(max_items, 40)}"
    seen = seen_sha256 if seen_sha256 is not None else set()

    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=35.0, follow_redirects=True) as client:
        resp = client.get(req_url)
        resp.raise_for_status()
        results = (resp.json() or {}).get("results") or []

    candidates: list[dict[str, Any]] = []
    latest_cursor = cursor_state
    for doc in results[:max_items]:
        doc_num = str(doc.get("document_number") or "").strip()
        title = re.sub(r"\s+", " ", str(doc.get("title") or "")).strip()
        url = str(doc.get("html_url") or "").strip()
        pub = _normalize_date_iso(str(doc.get("publication_date") or ""))
        abstract = str(doc.get("abstract") or "").strip()
        if not title or not url:
            continue
        agencies = [str(a.get("name") or "").strip() for a in (doc.get("agencies") or []) if isinstance(a, dict)]
        agencies = [a for a in agencies if a]
        citation = str(doc.get("citation") or doc_num).strip()
        text = (
            f"{title}\nFederal Register Citation: {citation} | Agencies: {', '.join(agencies) or 'US Federal'} | Published: {pub}\n"
            f"Canonical URL: {url}\n\n{abstract or title}"
        ).strip()
        sha = hashlib.sha256(f"fr:{doc_num}|{url}|{abstract}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", sid, doc_num or url),
            source_id=sid,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="paper",
            content_sha256=sha,
            authors=agencies,
        )
        candidates.append({"artifact": art, "text": text, "cursor_key": f"{pub}|{doc_num}"})
        if latest_cursor is None or f"{pub}|{doc_num}" > latest_cursor:
            latest_cursor = f"{pub}|{doc_num}"

    arts, atoms = _mine_items_parallel(
        candidates,
        ember=ember,
        subq=subq,
        seen_sha256=seen,
        max_workers=max_workers,
        gate_with_snap=True,
    )
    return arts, atoms, latest_cursor
