"""Primary-source ingestion modules (ArXiv, archival web/texts, and 10-min 16kHz podcast WAV mining)."""

from machines.ingest.arxiv import (
    ATOM_MINING_RESPONSE_FORMAT,
    extract_pdf_pages_text,
    ingest_arxiv_papers,
    parse_arxiv_atom_xml,
    query_arxiv_api,
    render_pdf_pages_png,
    run_paced_subprocess,
    select_high_signal_pdf_pages,
)
from machines.ingest.podcast_audio import (
    format_chunk_window,
    ingest_podcast_audio,
    slice_audio_to_16khz_wav_chunks,
)
from machines.ingest.web_archival import (
    fetch_archival_web_text,
    ingest_web_or_feed_source,
    mine_atoms_from_text,
    parse_hf_daily_papers,
    parse_hn_algolia,
    parse_rss_or_atom_feed,
    partition_atoms_by_role,
    read_local_inbox_drops,
    strip_html_clean,
)

__all__ = [
    "ATOM_MINING_RESPONSE_FORMAT",
    "extract_pdf_pages_text",
    "fetch_archival_web_text",
    "format_chunk_window",
    "ingest_arxiv_papers",
    "ingest_podcast_audio",
    "ingest_web_or_feed_source",
    "mine_atoms_from_text",
    "parse_arxiv_atom_xml",
    "parse_hf_daily_papers",
    "parse_hn_algolia",
    "parse_rss_or_atom_feed",
    "partition_atoms_by_role",
    "query_arxiv_api",
    "read_local_inbox_drops",
    "render_pdf_pages_png",
    "run_paced_subprocess",
    "select_high_signal_pdf_pages",
    "slice_audio_to_16khz_wav_chunks",
    "strip_html_clean",
]
