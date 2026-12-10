"""Provenance & Organism schemas using non-sequential content-hash IDs."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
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


@dataclass
class SentenceBinding:
    sentence: str
    atom_ids: list[str]
    grounded: bool


@dataclass
class LensGloss:
    lens_id: str
    label: str
    stance: str  # mechanism | precedent | testimony | audit | schism
    headline: str
    body: str
    atom_ids: list[str]
    orthogonality_score: float = 1.0


@dataclass
class FossilLayer:
    superseded_edition: str
    former_belief: str
    rupture_note: str
    breaking_atom_ids: list[str]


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
