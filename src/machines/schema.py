"""Provenance & Organism schemas using non-sequential content-hash IDs."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def make_short_id(prefix: str, *parts: str, length: int = 6) -> str:
    """Deterministic, non-sequential hash ID (e.g. 'atm_9f3c2a').

    Prevents small models from pattern-completing sequential date IDs like atm_20250120_004.
    """
    h = hashlib.blake2b("|".join(parts).encode("utf-8"), digest_size=8).hexdigest()
    return f"{prefix}_{h[:length]}"


@dataclass
class Artifact:
    artifact_id: str
    source_id: str
    title: str
    canonical_url: str
    published_at: str
    media_type: str  # pdf | audio | video | web | book | paper | post
    content_sha256: str
    authors: list[str] = field(default_factory=list)
    archive_uri: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Artifact":
        return cls(
            artifact_id=str(d["artifact_id"]),
            source_id=str(d.get("source_id", "primary_archive")),
            title=str(d["title"]),
            canonical_url=str(d.get("canonical_url", "")),
            published_at=str(d.get("published_at", "")),
            media_type=str(d.get("media_type", "paper")),
            content_sha256=str(
                d.get("content_sha256")
                or hashlib.sha256(f"{d['artifact_id']}:{d['title']}".encode("utf-8")).hexdigest()
            ),
            authors=list(d.get("authors") or []),
            archive_uri=d.get("archive_uri"),
        )


@dataclass
class Atom:
    atom_id: str
    artifact_id: str
    atom_type: str  # claim | verbatim_quote | metric | prediction | coinage | artifact_detail | cultural_signal
    locator: str  # e.g. "p. 4, Fig. 1(a)" | "01:14:22" | "Note G (1843)"
    verbatim_excerpt: str
    summary: str
    entities: list[str] = field(default_factory=list)
    role_affinity: str = "spine"  # spine | systems_builder | long_duree_historian | ethnographer | adversarial_auditor
    target_date: str | None = None
    falsifiable_condition: str | None = None

    @classmethod
    def create(
        cls,
        artifact_id: str,
        atom_type: str,
        locator: str,
        verbatim_excerpt: str,
        summary: str,
        entities: list[str] | None = None,
        role_affinity: str = "spine",
        target_date: str | None = None,
        falsifiable_condition: str | None = None,
    ) -> "Atom":
        aid = make_short_id("atm", artifact_id, locator, verbatim_excerpt[:120], summary[:80])
        return cls(
            atom_id=aid,
            artifact_id=artifact_id,
            atom_type=atom_type,
            locator=locator,
            verbatim_excerpt=verbatim_excerpt,
            summary=summary,
            entities=entities or [],
            role_affinity=role_affinity,
            target_date=target_date,
            falsifiable_condition=falsifiable_condition,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Atom":
        return cls(
            atom_id=str(d["atom_id"]),
            artifact_id=str(d["artifact_id"]),
            atom_type=str(d.get("atom_type", "claim")),
            locator=str(d.get("locator", "")),
            verbatim_excerpt=str(d.get("verbatim_excerpt", "")),
            summary=str(d.get("summary", "")),
            entities=list(d.get("entities") or []),
            role_affinity=str(d.get("role_affinity", "spine")),
            target_date=d.get("target_date"),
            falsifiable_condition=d.get("falsifiable_condition"),
        )


@dataclass
class SentenceBinding:
    sentence: str
    atom_ids: list[str]
    grounded: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SentenceBinding":
        atom_ids = list(d.get("atom_ids") or [])
        return cls(
            sentence=str(d["sentence"]),
            atom_ids=atom_ids,
            grounded=bool(d.get("grounded", bool(atom_ids))),
        )


@dataclass
class LensGloss:
    lens_id: str
    label: str
    stance: str  # mechanism | precedent | testimony | audit | schism
    headline: str
    body: str
    atom_ids: list[str]
    orthogonality_score: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LensGloss":
        return cls(
            lens_id=str(d["lens_id"]),
            label=str(d["label"]),
            stance=str(d.get("stance", "mechanism")),
            headline=str(d["headline"]),
            body=str(d["body"]),
            atom_ids=list(d.get("atom_ids") or []),
            orthogonality_score=float(d.get("orthogonality_score", 1.0)),
        )


@dataclass
class FossilLayer:
    superseded_edition: str
    former_belief: str
    rupture_note: str
    breaking_atom_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FossilLayer":
        return cls(
            superseded_edition=str(d["superseded_edition"]),
            former_belief=str(d["former_belief"]),
            rupture_note=str(d["rupture_note"]),
            breaking_atom_ids=list(d.get("breaking_atom_ids") or []),
        )


@dataclass
class SpineBlock:
    block_id: str
    prose: str
    bindings: list[SentenceBinding]
    glosses: list[LensGloss] = field(default_factory=list)
    fossils: list[FossilLayer] = field(default_factory=list)
    quality_metrics: dict[str, float] = field(default_factory=dict)

    @property
    def all_atom_ids(self) -> list[str]:
        seen: list[str] = []
        for b in self.bindings:
            for aid in b.atom_ids:
                if aid not in seen:
                    seen.append(aid)
        return seen

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SpineBlock":
        return cls(
            block_id=str(d["block_id"]),
            prose=str(d["prose"]),
            bindings=[SentenceBinding.from_dict(x) for x in d.get("bindings") or []],
            glosses=[LensGloss.from_dict(x) for x in d.get("glosses") or []],
            fossils=[FossilLayer.from_dict(x) for x in d.get("fossils") or []],
            quality_metrics={str(k): float(v) for k, v in (d.get("quality_metrics") or {}).items()},
        )


@dataclass
class FigurePlate:
    figure_id: str  # e.g. "FIG 01.1"
    title: str
    caption: str
    svg_path: str  # relative to chapter dir, e.g. "figures/fig_01_1.svg"
    png_fallback_path: str | None = None  # relative to chapter dir, e.g. "figures/fig_01_1.png"
    source_line: str = ""
    after_section_index: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "FigurePlate":
        return cls(
            figure_id=str(d["figure_id"]),
            title=str(d["title"]),
            caption=str(d.get("caption", "")),
            svg_path=str(d["svg_path"]),
            png_fallback_path=d.get("png_fallback_path"),
            source_line=str(d.get("source_line", "")),
            after_section_index=int(d.get("after_section_index", 0)),
        )


@dataclass
class ChapterSection:
    section_id: str
    number_label: str  # e.g. "01.1"
    title: str
    blocks: list[SpineBlock] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ChapterSection":
        return cls(
            section_id=str(d["section_id"]),
            number_label=str(d.get("number_label", "")),
            title=str(d["title"]),
            blocks=[SpineBlock.from_dict(b) for b in d.get("blocks") or []],
        )


@dataclass
class LexiconEntry:
    term: str
    slug: str
    category: str  # mechanism | vernacular | paradigm | benchmark | doctrine
    primer_title: str
    primer_summary: str
    coined_at: str = ""
    coined_by: str = ""
    semantic_drift: str = ""
    chapter_refs: list[int] = field(default_factory=list)
    atom_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "LexiconEntry":
        term = str(d["term"])
        slug = str(d.get("slug") or term.lower().replace(" ", "-").replace("/", "-"))
        return cls(
            term=term,
            slug=slug,
            category=str(d.get("category", "mechanism")),
            primer_title=str(d.get("primer_title") or term),
            primer_summary=str(d["primer_summary"]),
            coined_at=str(d.get("coined_at", "")),
            coined_by=str(d.get("coined_by", "")),
            semantic_drift=str(d.get("semantic_drift", "")),
            chapter_refs=[int(x) for x in (d.get("chapter_refs") or [])],
            atom_ids=list(d.get("atom_ids") or []),
        )


@dataclass
class ProphecyRecord:
    prophecy_id: str
    speaker: str
    stated_at: str
    target_date: str
    claim: str
    falsifiable_condition: str
    status: str = "pending"  # pending | vindicated | partially_vindicated | falsified | molted
    verdict_summary: str = ""
    chapter_number: int = 0
    atom_ids: list[str] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        speaker: str,
        stated_at: str,
        target_date: str,
        claim: str,
        falsifiable_condition: str,
        status: str = "pending",
        verdict_summary: str = "",
        chapter_number: int = 0,
        atom_ids: list[str] | None = None,
    ) -> "ProphecyRecord":
        pid = make_short_id("prp", speaker, stated_at, target_date, claim[:100])
        return cls(
            prophecy_id=pid,
            speaker=speaker,
            stated_at=stated_at,
            target_date=target_date,
            claim=claim,
            falsifiable_condition=falsifiable_condition,
            status=status,
            verdict_summary=verdict_summary,
            chapter_number=chapter_number,
            atom_ids=atom_ids or [],
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ProphecyRecord":
        pid = str(
            d.get("prophecy_id")
            or make_short_id("prp", str(d.get("speaker", "")), str(d.get("stated_at", "")), str(d.get("claim", ""))[:80])
        )
        return cls(
            prophecy_id=pid,
            speaker=str(d["speaker"]),
            stated_at=str(d.get("stated_at", "")),
            target_date=str(d.get("target_date", "")),
            claim=str(d["claim"]),
            falsifiable_condition=str(d.get("falsifiable_condition", "")),
            status=str(d.get("status", "pending")),
            verdict_summary=str(d.get("verdict_summary", "")),
            chapter_number=int(d.get("chapter_number", 0)),
            atom_ids=list(d.get("atom_ids") or []),
        )


@dataclass
class CrossStratumLink:
    link_id: str
    from_chapter: int
    from_block_id: str
    to_chapter: int
    to_block_id: str
    relation: str  # echoes | overturns | fulfills_prophecy | falsifies_prophecy | jevons_rebound | lineage
    synthesis_note: str
    supporting_atom_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "CrossStratumLink":
        lid = str(
            d.get("link_id")
            or make_short_id(
                "lnk",
                str(d["from_chapter"]),
                str(d.get("from_block_id", "")),
                str(d["to_chapter"]),
                str(d.get("relation", "")),
            )
        )
        return cls(
            link_id=lid,
            from_chapter=int(d["from_chapter"]),
            from_block_id=str(d.get("from_block_id", "")),
            to_chapter=int(d["to_chapter"]),
            to_block_id=str(d.get("to_block_id", "")),
            relation=str(d.get("relation", "echoes")),
            synthesis_note=str(d["synthesis_note"]),
            supporting_atom_ids=list(d.get("supporting_atom_ids") or []),
        )


@dataclass
class ChapterAST:
    chapter_number: int
    slug: str
    stratum_id: str
    stratum_roman: str
    stratum_title: str
    span: str
    title: str
    subtitle: str
    opening_anchor: str = ""
    epigraph_quote: str = ""
    epigraph_attribution: str = ""
    frontispiece_path: str | None = "frontispiece.png"
    frontispiece_caption: str = ""
    figures: list[FigurePlate] = field(default_factory=list)
    sections: list[ChapterSection] = field(default_factory=list)
    lexicon_terms: list[LexiconEntry] = field(default_factory=list)
    prophecies: list[ProphecyRecord] = field(default_factory=list)
    cross_stratum_links: list[CrossStratumLink] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
    edition: str = "2026.12"
    compiled_at: str = ""

    @property
    def chapter_dir_name(self) -> str:
        return f"ch{self.chapter_number:02d}_{self.slug}"

    @property
    def all_blocks(self) -> list[SpineBlock]:
        out: list[SpineBlock] = []
        for sec in self.sections:
            out.extend(sec.blocks)
        return out

    @property
    def all_referenced_atom_ids(self) -> list[str]:
        seen: list[str] = []
        for blk in self.all_blocks:
            for aid in blk.all_atom_ids:
                if aid not in seen:
                    seen.append(aid)
            for g in blk.glosses:
                for aid in g.atom_ids:
                    if aid not in seen:
                        seen.append(aid)
            for f in blk.fossils:
                for aid in f.breaking_atom_ids:
                    if aid not in seen:
                        seen.append(aid)
        return seen

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ChapterAST":
        return cls(
            chapter_number=int(d["chapter_number"]),
            slug=str(d["slug"]),
            stratum_id=str(d["stratum_id"]),
            stratum_roman=str(d.get("stratum_roman", "0")),
            stratum_title=str(d.get("stratum_title", "")),
            span=str(d.get("span", "")),
            title=str(d["title"]),
            subtitle=str(d.get("subtitle", "")),
            opening_anchor=str(d.get("opening_anchor", "")),
            epigraph_quote=str(d.get("epigraph_quote", "")),
            epigraph_attribution=str(d.get("epigraph_attribution", "")),
            frontispiece_path=d.get("frontispiece_path"),
            frontispiece_caption=str(d.get("frontispiece_caption", "")),
            figures=[FigurePlate.from_dict(x) for x in d.get("figures") or []],
            sections=[ChapterSection.from_dict(x) for x in d.get("sections") or []],
            lexicon_terms=[LexiconEntry.from_dict(x) for x in d.get("lexicon_terms") or []],
            prophecies=[ProphecyRecord.from_dict(x) for x in d.get("prophecies") or []],
            cross_stratum_links=[CrossStratumLink.from_dict(x) for x in d.get("cross_stratum_links") or []],
            artifacts=[Artifact.from_dict(x) for x in d.get("artifacts") or []],
            edition=str(d.get("edition", "2026.12")),
            compiled_at=str(d.get("compiled_at", "")),
        )


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s:
            out.append(json.loads(s))
    return out


def save_chapter_bundle(
    chapter_dir: Path,
    ast: ChapterAST,
    atoms: list[Atom],
    artifacts: list[Artifact] | None = None,
) -> None:
    """Persist a self-contained chapter directory without touching SQLite."""
    chapter_dir.mkdir(parents=True, exist_ok=True)
    arts = artifacts if artifacts is not None else ast.artifacts
    if arts and not ast.artifacts:
        ast.artifacts = list(arts)
    write_jsonl(chapter_dir / "atoms.jsonl", [a.to_dict() for a in atoms])
    if arts:
        write_jsonl(chapter_dir / "artifacts.jsonl", [a.to_dict() for a in arts])
    (chapter_dir / "chapter_ast.json").write_text(
        json.dumps(ast.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def load_chapter_bundle(chapter_dir: Path) -> tuple[ChapterAST, list[Atom], list[Artifact]]:
    """Load chapter_ast.json, atoms.jsonl, and artifacts.jsonl from a chapter directory."""
    ast_data = json.loads((chapter_dir / "chapter_ast.json").read_text(encoding="utf-8"))
    ast = ChapterAST.from_dict(ast_data)
    atoms = [Atom.from_dict(x) for x in read_jsonl(chapter_dir / "atoms.jsonl")]
    art_rows = read_jsonl(chapter_dir / "artifacts.jsonl")
    artifacts = [Artifact.from_dict(x) for x in art_rows] if art_rows else list(ast.artifacts)
    return ast, atoms, artifacts


def discover_chapter_dirs(corpus_dir: Path) -> list[Path]:
    """Return compiled chapter directories sorted by chapter number."""
    strata_dir = corpus_dir / "strata"
    if not strata_dir.exists():
        return []
    dirs = [
        p
        for p in strata_dir.iterdir()
        if p.is_dir() and (p / "chapter_ast.json").exists()
    ]
    return sorted(dirs, key=lambda p: p.name)
