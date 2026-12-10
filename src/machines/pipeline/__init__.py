"""Multi-pass editorial, chapter compiler, corpus-to-SQLite indexer, and lifecycle operations."""

from machines.pipeline.chapter_compiler import (
    ChapterCompiler,
    render_svg_png_fallback,
    render_swiss_stratum_figure_svg,
)
from machines.pipeline.editorial import (
    EditorialEngine,
    auto_ground_blocks_citations,
    auto_ground_chapter_citations,
    best_matching_atom_ids,
    is_factual_sentence,
    validate_chapter_citations,
)
from machines.pipeline.indexer import index_corpus_to_sqlite
from machines.pipeline.lifecycle import run_forage, run_molt, run_synthesize

__all__ = [
    "ChapterCompiler",
    "EditorialEngine",
    "auto_ground_blocks_citations",
    "auto_ground_chapter_citations",
    "best_matching_atom_ids",
    "index_corpus_to_sqlite",
    "is_factual_sentence",
    "render_svg_png_fallback",
    "render_swiss_stratum_figure_svg",
    "run_forage",
    "run_molt",
    "run_synthesize",
    "validate_chapter_citations",
]
