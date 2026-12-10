"""Archival web text, RSS/Atom, HF Daily Papers, HN Algolia, and local inbox Atom miner."""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx

from machines.clients.ember import EmberClient
from machines.config import ROOT_DIR, assert_disk_headroom
from machines.ingest.arxiv import (
    ATOM_MINING_RESPONSE_FORMAT,
    ATOM_TYPES,
    ROLE_AFFINITIES,
    USER_AGENT,
)
from machines.schema import Artifact, Atom, make_short_id

WEB_MINER_SYSTEM_PROMPT = """You are the Primary Archival Miner for *The Book of the Machines*, a definitive historical monograph on artificial intelligence.

Extract high-signal primary Atoms strictly grounded in the source text:
- Record exact locators (section headings, paragraph/chapter labels, dated entry timestamps, or table names).
- Quote primary statements verbatim in `verbatim_excerpt` and distill concrete facts (dates, names, quantities, mechanisms) in `summary`.
- Partition extracted Atoms across all relevant `role_affinity` perspectives:
  - `spine`: central event, release milestone, core claim, or primary historical anchor.
  - `systems_builder`: technical mechanism, architecture, compute/token economics, code or eval detail.
  - `long_duree_historian`: historical echo, institutional power, economic dynamic, or overturned orthodoxy.
  - `ethnographer`: real human reaction, practitioner vernacular, labor/cultural friction, or lived testimony.
  - `adversarial_auditor`: methodological caveat, missing ablation, narrow benchmark assumption, or failure mode.
- For dated forecasts, set `atom_type` to `prediction` and populate `target_date` and `falsifiable_condition`; otherwise set both to `null`.
"""

_AI_TOPIC_RE = re.compile(
    r"\b(?:ai|llm|llms|gpt|claude|gemini|deepseek|llama|qwen|mistral|muse|subq|transformer|"
    r"neural|model|models|agent|agents|rl|reinforcement|gpu|nvidia|cuda|tpu|compute|arxiv|"
    r"benchmark|inference|training|diffusion|robotics|openai|anthropic|deepmind)\b",
    re.IGNORECASE,
)


class _CleanTextHTMLParser(HTMLParser):
    _BLOCK_TAGS = {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "pre",
        "article",
        "section",
        "header",
        "footer",
    }
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "iframe"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self.title: str = ""
        self._in_title = False
        self.links: list[tuple[str, str]] = []
        self._curr_href: str | None = None
        self._curr_link_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = True
        if t in self._BLOCK_TAGS:
            self._chunks.append("\n")
        if t == "a":
            attr_map = dict(attrs)
            href = (attr_map.get("href") or "").strip()
            if href:
                self._curr_href = href
                self._curr_link_text = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if t == "title":
            self._in_title = False
        if t in self._BLOCK_TAGS:
            self._chunks.append("\n")
        if t == "a" and self._curr_href is not None:
            label = re.sub(r"\s+", " ", "".join(self._curr_link_text)).strip()
            self.links.append((self._curr_href, label))
            self._curr_href = None
            self._curr_link_text = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title and not self.title:
            self.title = re.sub(r"\s+", " ", data).strip()
        if self._curr_href is not None:
            self._curr_link_text.append(data)
        self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in raw.splitlines()]
        compact: list[str] = []
        prev_blank = False
        for line in lines:
            if not line:
                if not prev_blank and compact:
                    compact.append("")
                prev_blank = True
            else:
                compact.append(line)
                prev_blank = False
        return "\n".join(compact).strip()


def strip_html_clean(raw_html: str) -> str:
    """Strip scripts, styles, comments, and HTML markup cleanly into readable archival text."""
    if not raw_html:
        return ""
    cleaned = re.sub(r"<!--.*?-->", " ", raw_html, flags=re.DOTALL)
    cleaned = re.sub(
        r"<(script|style|noscript|svg|template)\b[^>]*>.*?</\1>",
        " ",
        cleaned,
        flags=re.IGNORECASE | re.DOTALL,
    )
    parser = _CleanTextHTMLParser()
    parser.feed(cleaned)
    parser.close()
    return html.unescape(parser.get_text())


def _normalize_date_iso(raw_date: str) -> str:
    s = (raw_date or "").strip()
    if not s:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if re.match(r"^\d{4}-\d{2}-\d{2}", s):
        return s[:10]
    try:
        dt = parsedate_to_datetime(s)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
    except Exception:
        return s[:25]


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def parse_rss_or_atom_feed(
    xml_text: str,
    *,
    source_id: str = "rss_feed",
) -> list[dict[str, Any]]:
    """Parse RSS 2.0 or Atom XML feeds (including podcast audio enclosures)."""
    root = ET.fromstring(xml_text.strip())
    items: list[dict[str, Any]] = []

    # Collect <item> (RSS) or <entry> (Atom)
    candidates = [el for el in root.iter() if _local_tag(el.tag) in {"item", "entry"}]
    for el in candidates:
        title = ""
        link = ""
        published = ""
        description = ""
        content_encoded = ""
        authors: list[str] = []
        enclosure_url = ""
        enclosure_type = ""

        for child in list(el):
            ctag = _local_tag(child.tag)
            text = (child.text or "").strip()
            if ctag == "title" and text:
                title = re.sub(r"\s+", " ", strip_html_clean(text))
            elif ctag == "link":
                href = child.attrib.get("href", "").strip()
                rel = child.attrib.get("rel", "alternate").lower()
                if href and (not link or rel == "alternate"):
                    link = href
                elif text and not link:
                    link = text
            elif ctag in {"pubdate", "published", "updated", "date"} and text and not published:
                published = _normalize_date_iso(text)
            elif ctag in {"description", "summary"} and text:
                description = strip_html_clean(text)
            elif ctag in {"encoded", "content"} and text:
                content_encoded = strip_html_clean(text)
            elif ctag in {"author", "creator"}:
                name_sub = next((sub for sub in list(child) if _local_tag(sub.tag) == "name"), None)
                author_val = (name_sub.text if name_sub is not None else text) or ""
                author_val = re.sub(r"\s+", " ", author_val).strip()
                if author_val:
                    authors.append(author_val)
            elif ctag == "enclosure":
                e_url = child.attrib.get("url", "").strip()
                e_type = child.attrib.get("type", "").strip()
                if e_url:
                    enclosure_url = e_url
                    enclosure_type = e_type

        full_text = content_encoded if len(content_encoded) > len(description) else description
        if not title and not link and not full_text:
            continue

        body_for_hash = f"{source_id}|{title}|{link}|{full_text}"
        sha = hashlib.sha256(body_for_hash.encode("utf-8")).hexdigest()
        media_type = "audio" if (enclosure_url and "audio" in enclosure_type.lower()) else "web"
        art = Artifact(
            artifact_id=make_short_id("art", source_id, link or title, published),
            source_id=source_id,
            title=title or link,
            canonical_url=link,
            published_at=published or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            media_type=media_type,
            content_sha256=sha,
            authors=authors,
            archive_uri=enclosure_url or None,
        )
        items.append(
            {
                "artifact": art,
                "text": f"{title}\n\n{full_text}".strip(),
                "cursor_key": f"{art.published_at}|{link or title}",
                "enclosure_url": enclosure_url or None,
                "enclosure_type": enclosure_type or None,
            }
        )
    return items


def parse_hf_daily_papers(
    payload: Any,
    *,
    source_id: str = "hf_daily_papers",
) -> list[dict[str, Any]]:
    """Parse HuggingFace /api/daily_papers JSON array."""
    rows = payload if isinstance(payload, list) else (payload.get("papers") or [])
    items: list[dict[str, Any]] = []
    for row in rows:
        paper = row.get("paper") if isinstance(row.get("paper"), dict) else row
        pid = str(paper.get("id") or row.get("id") or "").strip()
        title = re.sub(r"\s+", " ", str(paper.get("title") or row.get("title") or "")).strip()
        summary = re.sub(r"\s+", " ", str(paper.get("summary") or row.get("summary") or "")).strip()
        pub = _normalize_date_iso(str(paper.get("publishedAt") or row.get("publishedAt") or ""))
        upvotes = paper.get("upvotes", row.get("upvotes", 0))
        raw_authors = paper.get("authors") or []
        authors: list[str] = []
        for a in raw_authors:
            if isinstance(a, dict):
                nm = str(a.get("name") or (a.get("user") or {}).get("fullname") or "").strip()
                if nm:
                    authors.append(nm)
            elif str(a).strip():
                authors.append(str(a).strip())
        if not title:
            continue
        url = f"https://arxiv.org/abs/{pid}" if pid else f"https://huggingface.co/papers/{pid}"
        text = f"{title} (arXiv:{pid}, HF upvotes: {upvotes})\n\n{summary}".strip()
        sha = hashlib.sha256(f"hf:{pid}|{title}|{summary}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", f"hf:{pid or title}"),
            source_id=source_id,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="paper",
            content_sha256=sha,
            authors=authors,
        )
        items.append(
            {
                "artifact": art,
                "text": text,
                "cursor_key": f"{pub}|{pid or title}",
            }
        )
    return items


def parse_hn_algolia(
    payload: dict[str, Any],
    *,
    source_id: str = "hn_ai_frontpage",
    ai_filter: bool = True,
) -> list[dict[str, Any]]:
    """Parse Hacker News Algolia search_by_date JSON payload."""
    hits = payload.get("hits") or []
    items: list[dict[str, Any]] = []
    for hit in hits:
        oid = str(hit.get("objectID") or "").strip()
        title = re.sub(r"\s+", " ", str(hit.get("title") or "")).strip()
        if not title:
            continue
        story_text = strip_html_clean(str(hit.get("story_text") or ""))
        if ai_filter and not _AI_TOPIC_RE.search(f"{title} {story_text}"):
            continue
        url = str(hit.get("url") or f"https://news.ycombinator.com/item?id={oid}").strip()
        pub = _normalize_date_iso(str(hit.get("created_at") or ""))
        points = int(hit.get("points") or 0)
        num_comments = int(hit.get("num_comments") or 0)
        author = str(hit.get("author") or "").strip()

        text = (
            f"{title}\n"
            f"HN Discussion: https://news.ycombinator.com/item?id={oid} "
            f"({points} points, {num_comments} comments, posted by {author} on {pub})\n"
            f"Canonical URL: {url}\n\n{story_text}"
        ).strip()
        sha = hashlib.sha256(f"hn:{oid}|{title}|{url}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", f"hn:{oid or title}"),
            source_id=source_id,
            title=title,
            canonical_url=url,
            published_at=pub,
            media_type="post",
            content_sha256=sha,
            authors=[author] if author else [],
            archive_uri=f"https://news.ycombinator.com/item?id={oid}" if oid else None,
        )
        items.append(
            {
                "artifact": art,
                "text": text,
                "cursor_key": f"{pub}|{oid}",
            }
        )
    return items


def read_local_inbox_drops(
    inbox_dir: Path,
    *,
    source_id: str = "founder_inbox",
) -> list[dict[str, Any]]:
    """Load founder taste drops from `inbox/*.json`."""
    if not inbox_dir.exists():
        return []
    items: list[dict[str, Any]] = []
    for path in sorted(inbox_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        drop_id = str(data.get("drop_id") or path.stem)
        raw_item = str(data.get("item") or data.get("title") or "").strip()
        note = str(data.get("note") or data.get("text") or "").strip()
        dropped_at = _normalize_date_iso(str(data.get("dropped_at") or ""))
        if not raw_item and not note:
            continue
        is_url = raw_item.startswith(("http://", "https://"))
        title = str(data.get("title") or raw_item or f"Inbox Drop {drop_id}")
        body = f"Founder Drop: {raw_item}\nEditorial Note: {note}".strip()
        sha = hashlib.sha256(f"inbox:{drop_id}|{raw_item}|{note}".encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", source_id, drop_id, raw_item),
            source_id=source_id,
            title=title,
            canonical_url=raw_item if is_url else f"inbox://{drop_id}",
            published_at=dropped_at,
            media_type="web" if is_url else "post",
            content_sha256=sha,
            authors=list(data.get("authors") or ["Founder Inbox"]),
        )
        items.append(
            {
                "artifact": art,
                "text": body,
                "fetch_url": raw_item if is_url else None,
                "cursor_key": f"{dropped_at}|{drop_id}",
            }
        )
    return items


def fetch_archival_web_text(
    url: str,
    *,
    source_id: str = "web_archive",
    title: str = "",
    published_at: str = "",
    authors: list[str] | None = None,
    scratch_dir: Path | None = None,
    min_free_gb: float = 10.0,
    timeout: float = 30.0,
) -> tuple[Artifact, str]:
    """Fetch a public archival text or HTML page, strip markup cleanly, and return (Artifact, clean_text)."""
    base_scratch = scratch_dir or (ROOT_DIR / "scratch")
    assert_disk_headroom(min_free_gb, base_scratch)
    base_scratch.mkdir(parents=True, exist_ok=True)
    job_dir = base_scratch / f"web_{uuid.uuid4().hex[:10]}"
    job_dir.mkdir(parents=True, exist_ok=True)

    try:
        with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            raw_text = resp.text
            ctype = resp.headers.get("content-type", "").lower()

        tmp_file = job_dir / "payload.txt"
        tmp_file.write_text(raw_text, encoding="utf-8")

        extracted_title = title
        if "html" in ctype or "<html" in raw_text[:800].lower() or "<body" in raw_text[:1500].lower():
            parser = _CleanTextHTMLParser()
            cleaned = re.sub(r"<!--.*?-->", " ", raw_text, flags=re.DOTALL)
            parser.feed(cleaned)
            parser.close()
            if not extracted_title and parser.title:
                extracted_title = parser.title
            clean_text = html.unescape(parser.get_text())
        else:
            clean_text = raw_text.strip()

        sha = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
        art = Artifact(
            artifact_id=make_short_id("art", source_id, url),
            source_id=source_id,
            title=extracted_title or url,
            canonical_url=url,
            published_at=_normalize_date_iso(published_at),
            media_type="web",
            content_sha256=sha,
            authors=list(authors or []),
        )
        return art, clean_text
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)


def partition_atoms_by_role(atoms: list[Atom]) -> list[Atom]:
    """Ensure mined Atoms partition cleanly across spine and orthogonal marginalia roles."""
    if len(atoms) < 2:
        return atoms
    distinct_roles = {a.role_affinity for a in atoms if a.role_affinity in ROLE_AFFINITIES}
    if len(distinct_roles) >= min(3, len(atoms)):
        return atoms

    # Deterministically assign orthogonal lenses after keeping primary anchor atom(s) on spine
    role_cycle = list(ROLE_AFFINITIES)
    for idx, atom in enumerate(atoms):
        if idx == 0:
            atom.role_affinity = "spine"
        else:
            low = f"{atom.summary} {atom.verbatim_excerpt}".lower()
            if any(k in low for k in ("ablation", "caveat", "limitation", "failed", "narrow", "bias")):
                atom.role_affinity = "adversarial_auditor"
            elif any(k in low for k in ("worker", "user", "student", "artist", "slang", "public", "human")):
                atom.role_affinity = "ethnographer"
            elif any(k in low for k in ("1843", "1863", "1956", "1973", "history", "jevons", "winter", "precedent")):
                atom.role_affinity = "long_duree_historian"
            elif any(k in low for k in ("parameter", "token", "gpu", "flop", "architecture", "gradient", "latency")):
                atom.role_affinity = "systems_builder"
            else:
                atom.role_affinity = role_cycle[idx % len(role_cycle)]
    return atoms


def mine_atoms_from_text(
    ember: EmberClient | None,
    artifact: Artifact,
    text: str,
    *,
    max_atoms: int = 6,
    prompt_cache_key: str = "botm-web-mine-v1",
) -> list[Atom]:
    """Mine short-hash Atoms with partitioned role_affinity from archival or feed text."""
    clean = text.strip()
    if not clean:
        return []

    if ember is None:
        paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean) if len(p.strip()) >= 40]
        if not paragraphs:
            paragraphs = [clean[:500]]
        fallback_atoms: list[Atom] = []
        for idx, para in enumerate(paragraphs[:max_atoms]):
            role = ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)]
            fallback_atoms.append(
                Atom.create(
                    artifact_id=artifact.artifact_id,
                    atom_type="claim",
                    locator=f"{artifact.title[:48]} (§{idx + 1})",
                    verbatim_excerpt=para[:320],
                    summary=para[:240],
                    entities=list(artifact.authors[:3]),
                    role_affinity=role,
                )
            )
        return partition_atoms_by_role(fallback_atoms)

    res = ember.chat(
        messages=[
            {"role": "system", "content": WEB_MINER_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Source Title: {artifact.title}\n"
                    f"Published: {artifact.published_at}\n"
                    f"Canonical URL: {artifact.canonical_url}\n"
                    f"Authors: {', '.join(artifact.authors)}\n\n"
                    f"PRIMARY TEXT:\n{clean[:18000]}\n\n"
                    f"Extract up to {max_atoms} concrete primary Atoms partitioned across "
                    "`spine`, `systems_builder`, `long_duree_historian`, `ethnographer`, and `adversarial_auditor`."
                ),
            },
        ],
        reasoning_effort="low",
        response_format=ATOM_MINING_RESPONSE_FORMAT,
        prompt_cache_key=prompt_cache_key,
    )
    payload = json.loads(res.text)
    atoms: list[Atom] = []
    seen_ids: set[str] = set()
    for idx, row in enumerate((payload.get("atoms") or [])[:max_atoms]):
        excerpt = re.sub(r"\s+", " ", str(row.get("verbatim_excerpt") or "")).strip()
        summary = re.sub(r"\s+", " ", str(row.get("summary") or "")).strip()
        if not excerpt and not summary:
            continue
        role = str(row.get("role_affinity") or ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)])
        if role not in ROLE_AFFINITIES:
            role = ROLE_AFFINITIES[idx % len(ROLE_AFFINITIES)]
        atype = str(row.get("atom_type") or "claim")
        if atype not in ATOM_TYPES:
            atype = "claim"
        atom = Atom.create(
            artifact_id=artifact.artifact_id,
            atom_type=atype,
            locator=str(row.get("locator") or f"{artifact.title[:40]}, §{idx + 1}"),
            verbatim_excerpt=excerpt or summary,
            summary=summary or excerpt,
            entities=[str(e) for e in (row.get("entities") or []) if str(e).strip()],
            role_affinity=role,
            target_date=row.get("target_date") or None,
            falsifiable_condition=row.get("falsifiable_condition") or None,
        )
        if atom.atom_id not in seen_ids:
            seen_ids.add(atom.atom_id)
            atoms.append(atom)
    return partition_atoms_by_role(atoms)


def ingest_web_or_feed_source(
    source_cfg: dict[str, Any],
    *,
    ember: EmberClient | None,
    scratch_dir: Path | None = None,
    inbox_dir: Path | None = None,
    cursor_state: str | None = None,
    seen_sha256: set[str] | None = None,
    max_items: int = 5,
    min_free_gb: float = 10.0,
) -> tuple[list[Artifact], list[Atom], str | None]:
    """Ingest RSS/Atom, HTML web feeds, HF daily papers, HN Algolia, or local inbox drops."""
    base_scratch = scratch_dir or (ROOT_DIR / "scratch")
    assert_disk_headroom(min_free_gb, base_scratch)
    base_scratch.mkdir(parents=True, exist_ok=True)
    job_dir = base_scratch / f"feed_{uuid.uuid4().hex[:10]}"
    job_dir.mkdir(parents=True, exist_ok=True)

    source_id = str(source_cfg.get("id") or "web_source")
    kind = str(source_cfg.get("kind") or "web_feed")
    uri = str(source_cfg.get("uri") or "")
    known_hashes = set(seen_sha256 or set())

    try:
        candidates: list[dict[str, Any]] = []
        if kind == "local_inbox":
            target_inbox = inbox_dir or (ROOT_DIR / (uri or "inbox"))
            candidates = read_local_inbox_drops(target_inbox, source_id=source_id)
            with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20.0, follow_redirects=True) as client:
                for cand in candidates[:max_items]:
                    f_url = cand.get("fetch_url")
                    if f_url:
                        try:
                            r = client.get(f_url)
                            if r.status_code < 400:
                                fetched_clean = strip_html_clean(r.text)[:8000]
                                cand["text"] = f"{cand['text']}\n\n{fetched_clean}"
                        except Exception:
                            pass
        else:
            with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=35.0, follow_redirects=True) as client:
                resp = client.get(uri)
                resp.raise_for_status()
                if kind in {"rss", "podcast_rss"}:
                    candidates = parse_rss_or_atom_feed(resp.text, source_id=source_id)
                elif kind == "json_api":
                    candidates = parse_hf_daily_papers(resp.json(), source_id=source_id)
                elif kind == "hn_algolia":
                    candidates = parse_hn_algolia(resp.json(), source_id=source_id)
                elif kind == "web_feed":
                    raw_html = resp.text
                    if raw_html.lstrip().startswith("<?xml") or "<rss" in raw_html[:400] or "<feed" in raw_html[:400]:
                        candidates = parse_rss_or_atom_feed(raw_html, source_id=source_id)
                    else:
                        parser = _CleanTextHTMLParser()
                        parser.feed(re.sub(r"<!--.*?-->", " ", raw_html, flags=re.DOTALL))
                        parser.close()
                        clean_page = html.unescape(parser.get_text())
                        sha = hashlib.sha256(clean_page.encode("utf-8")).hexdigest()
                        art = Artifact(
                            artifact_id=make_short_id("art", source_id, uri),
                            source_id=source_id,
                            title=parser.title or source_id,
                            canonical_url=uri,
                            published_at=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                            media_type="web",
                            content_sha256=sha,
                        )
                        link_summary = "\n".join(
                            f"- {lbl}: {urljoin(uri, href)}"
                            for href, lbl in parser.links[:25]
                            if lbl and len(lbl) > 12
                        )
                        candidates = [
                            {
                                "artifact": art,
                                "text": f"{clean_page[:12000]}\n\nRecent Links:\n{link_summary}".strip(),
                                "cursor_key": f"{art.published_at}|{sha[:12]}",
                            }
                        ]

        artifacts: list[Artifact] = []
        atoms: list[Atom] = []
        high_water_cursor = cursor_state

        for cand in candidates:
            if len(artifacts) >= max_items:
                break
            ckey = str(cand.get("cursor_key") or "")
            if cursor_state and ckey and ckey <= cursor_state:
                continue
            art = cand["artifact"]
            if art.content_sha256 in known_hashes:
                continue
            known_hashes.add(art.content_sha256)
            artifacts.append(art)
            mined = mine_atoms_from_text(ember, art, cand.get("text") or "", max_atoms=5)
            atoms.extend(mined)
            if ckey and (high_water_cursor is None or ckey > high_water_cursor):
                high_water_cursor = ckey

        return artifacts, atoms, high_water_cursor
    finally:
        shutil.rmtree(job_dir, ignore_errors=True)
