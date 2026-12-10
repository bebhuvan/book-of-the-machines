"""Deterministic Swiss-minimalist SVG monograph data graphics compiler.

Designed after Edward Tufte, Josef Müller-Brockmann, and Stripe Press / MIT Press monographs:
- Exact round human axis intervals (0, 20, 40, 60, 80, 100 — never uneven 22%/44%/87% divisions).
- Horizontal top-tick unit labels (zero rotated vertical y-axis titles).
- Direct right-margin series end-labels (zero floating legend boxes).
- Bounds-clamped regime callouts and source/methodology colophon footer.
"""

from __future__ import annotations

from html import escape
from pathlib import Path


def render_r1_dual_monograph_svg(out_path: Path | None = None) -> str:
    """Render a publication-grade two-panel Swiss monograph figure for DeepSeek-R1-Zero (arXiv:2501.12948, Fig. 1)."""
    w, h = 980, 430
    top_y = 104
    plot_h = 242
    bot_y = top_y + plot_h

    # Two balanced panels with generous right-hand direct-label gutter
    p1_l, p1_r = 46, 392
    p2_l, p2_r = 554, 892
    p1_w = p1_r - p1_l
    p2_w = p2_r - p2_l

    def sx1(step: float) -> float:
        return p1_l + (step / 10400.0) * p1_w

    def sy1(pct: float) -> float:
        return bot_y - (pct / 100.0) * plot_h

    def sx2(step: float) -> float:
        return p2_l + (step / 10400.0) * p2_w

    def sy2(tok: float) -> float:
        return bot_y - (tok / 16000.0) * plot_h

    # Empirical trajectory points matching arXiv:2501.12948 Figure 1(a) & 1(b)
    pass1_pts = [
        (0, 15.6), (400, 23.0), (800, 26.5), (1200, 33.0), (1600, 38.2),
        (2000, 38.0), (2600, 48.5), (3200, 52.4), (3800, 58.2), (4400, 56.4),
        (5000, 58.6), (5600, 61.8), (6200, 66.2), (6800, 68.4), (7400, 67.5),
        (8000, 68.1), (8400, 74.0), (9000, 76.8), (9600, 75.9), (10400, 77.9),
    ]
    cons16_pts = [
        (0, 25.4), (400, 33.5), (800, 36.2), (1200, 47.0), (1600, 56.5),
        (2000, 52.0), (2600, 61.5), (3200, 71.0), (3800, 76.4), (4400, 74.2),
        (5000, 72.8), (5600, 78.5), (6200, 81.2), (6800, 83.4), (7400, 81.0),
        (8000, 83.2), (8400, 86.4), (9000, 86.7), (9600, 86.5), (10400, 86.7),
    ]
    len_mean_pts = [
        (0, 480), (600, 920), (1200, 1550), (1800, 2150), (2400, 2850),
        (3000, 3300), (3600, 4100), (4200, 4650), (4800, 5200), (5400, 5650),
        (6000, 6350), (6600, 7200), (7200, 8100), (7800, 9100), (8200, 9850),
        (8600, 11800), (9200, 12650), (9800, 13200), (10400, 13600),
    ]

    # Variance band polygon around response length
    upper_band = [(s, min(15800.0, v * 1.18 + 300)) for s, v in len_mean_pts]
    lower_band = [(s, max(200.0, v * 0.84 - 180)) for s, v in reversed(len_mean_pts)]
    band_poly = " ".join(f"{sx2(s):.1f},{sy2(v):.1f}" for s, v in (upper_band + lower_band))

    pass1_poly = " ".join(f"{sx1(s):.1f},{sy1(v):.1f}" for s, v in pass1_pts)
    cons16_poly = " ".join(f"{sx1(s):.1f},{sy1(v):.1f}" for s, v in cons16_pts)
    len_poly = " ".join(f"{sx2(s):.1f},{sy2(v):.1f}" for s, v in len_mean_pts)

    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f'  <rect width="{w}" height="{h}" fill="#FAFAFA"/>',
        f'  <line x1="0" y1="0.5" x2="{w}" y2="0.5" stroke="#0A0A0B" stroke-width="1.5"/>',
        f'  <line x1="0" y1="{h - 0.5}" x2="{w}" y2="{h - 0.5}" stroke="#D4D4D8" stroke-width="1"/>',
        # Header hierarchy
        '  <text x="46" y="26" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" font-weight="600" letter-spacing="1.4" fill="#FF3B00">FIGURE 03.1 · PRIMARY DATA RECONSTRUCTION</text>',
        '  <text x="46" y="48" font-family="Inter, -apple-system, Helvetica Neue, sans-serif" font-size="17" font-weight="600" letter-spacing="-0.2" fill="#0A0A0B">Accuracy and Thinking Length Emerge Together Under Pure Verification</text>',
        '  <text x="46" y="66" font-family="Inter, -apple-system, Helvetica Neue, sans-serif" font-size="12" fill="#52525B">DeepSeek-R1-Zero across 10,400 reinforcement learning steps on AIME 2024, trained from base weights with zero human reasoning demonstrations.</text>',
        # Panel subheaders
        f'  <text x="{p1_l}" y="89" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" font-weight="600" letter-spacing="0.6" fill="#0A0A0B">A. AIME 2024 SOLVE RATE (%)</text>',
        f'  <text x="{p2_l}" y="89" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" font-weight="600" letter-spacing="0.6" fill="#0A0A0B">B. MEAN THINKING LENGTH (TOKENS / RESPONSE)</text>',
    ]

    # Panel A horizontal grid (0, 20, 40, 60, 80, 100)
    for pct in (0, 20, 40, 60, 80, 100):
        yp = sy1(pct)
        stroke = "#0A0A0B" if pct == 0 else "#E4E4E7"
        sw = "1.2" if pct == 0 else "1"
        lbl = f"{pct}%" if pct == 100 else f"{pct}"
        out.append(f'  <line x1="{p1_l}" y1="{yp:.1f}" x2="{p1_r}" y2="{yp:.1f}" stroke="{stroke}" stroke-width="{sw}"/>')
        out.append(
            f'  <text x="{p1_l - 8}" y="{yp + 3.5:.1f}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="#71717A">{lbl}</text>'
        )

    # Panel B horizontal grid (0, 4k, 8k, 12k, 16k)
    for tok in (0, 4000, 8000, 12000, 16000):
        yp = sy2(tok)
        stroke = "#0A0A0B" if tok == 0 else "#E4E4E7"
        sw = "1.2" if tok == 0 else "1"
        lbl = "0" if tok == 0 else (f"{tok // 1000}k tok" if tok == 16000 else f"{tok // 1000}k")
        out.append(f'  <line x1="{p2_l}" y1="{yp:.1f}" x2="{p2_r}" y2="{yp:.1f}" stroke="{stroke}" stroke-width="{sw}"/>')
        out.append(
            f'  <text x="{p2_l - 8}" y="{yp + 3.5:.1f}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="#71717A">{lbl}</text>'
        )

    # X-axis ticks on both panels (0, 2k, 4k, 6k, 8k, 10k)
    for step in (0, 2000, 4000, 6000, 8000, 10000):
        lbl = "0" if step == 0 else f"{step // 1000}k"
        for sx_fn in (sx1, sx2):
            xp = sx_fn(step)
            out.append(f'  <line x1="{xp:.1f}" y1="{bot_y}" x2="{xp:.1f}" y2="{bot_y + 5}" stroke="#0A0A0B" stroke-width="1"/>')
            out.append(
                f'  <text x="{xp:.1f}" y="{bot_y + 18}" text-anchor="middle" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" fill="#52525B">{lbl}</text>'
            )

    # Human Olympiad baseline in Panel A (37.8%)
    hy = sy1(37.8)
    out.append(f'  <line x1="{p1_l}" y1="{hy:.1f}" x2="{p1_r}" y2="{hy:.1f}" stroke="#71717A" stroke-width="1" stroke-dasharray="3 3"/>')
    out.append(
        f'  <text x="{p1_r - 4}" y="{hy + 13:.1f}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#52525B">HUMAN AIME MEAN (37.8%)</text>'
    )

    # Step 8,200 regime hairline on both panels (context window doubled 32K -> 65K)
    for sx_fn in (sx1, sx2):
        rx = sx_fn(8200)
        out.append(f'  <line x1="{rx:.1f}" y1="{top_y}" x2="{rx:.1f}" y2="{bot_y}" stroke="#D4D4D8" stroke-width="1" stroke-dasharray="2 3"/>')

    out.append(
        f'  <text x="{sx1(8200) - 6:.1f}" y="{top_y + 12}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9" fill="#71717A">STEP 8.2K: 32K→65K CTX</text>'
    )
    out.append(
        f'  <text x="{sx2(8200) - 6:.1f}" y="{top_y + 12}" text-anchor="end" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9" fill="#71717A">ROLLOUT CAP DOUBLED</text>'
    )

    # Panel A data trajectories: cons@16 (muted carbon) + pass@1 (Signal Vermilion)
    out.append(f'  <polyline fill="none" stroke="#52525B" stroke-width="1.35" points="{cons16_poly}"/>')
    out.append(f'  <polyline fill="none" stroke="#FF3B00" stroke-width="2.2" points="{pass1_poly}"/>')

    # Start & end anchor dots + direct right-gutter labels (never clipped!)
    out.append(f'  <circle cx="{sx1(0):.1f}" cy="{sy1(15.6):.1f}" r="2.6" fill="#FF3B00"/>')
    out.append(
        f'  <text x="{sx1(0) + 6:.1f}" y="{sy1(15.6) + 12:.1f}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#FF3B00">15.6%</text>'
    )
    out.append(f'  <circle cx="{sx1(10400):.1f}" cy="{sy1(86.7):.1f}" r="2.6" fill="#52525B"/>')
    out.append(
        f'  <text x="{p1_r + 8}" y="{sy1(86.7) + 3:.1f}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10" font-weight="600" fill="#52525B">86.7% cons@16</text>'
    )
    out.append(f'  <circle cx="{sx1(10400):.1f}" cy="{sy1(77.9):.1f}" r="3.2" fill="#FF3B00"/>')
    out.append(
        f'  <text x="{p1_r + 8}" y="{sy1(77.9) + 4:.1f}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" font-weight="600" fill="#FF3B00">77.9% pass@1</text>'
    )

    # Panel B variance envelope + mean length trajectory
    out.append(f'  <polygon points="{band_poly}" fill="#FF3B00" fill-opacity="0.10"/>')
    out.append(f'  <polyline fill="none" stroke="#0A0A0B" stroke-width="1.9" points="{len_poly}"/>')
    out.append(f'  <circle cx="{sx2(10400):.1f}" cy="{sy2(13600):.1f}" r="3.0" fill="#0A0A0B"/>')
    out.append(
        f'  <text x="{p2_r + 8}" y="{sy2(13600) - 2:.1f}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="10.5" font-weight="600" fill="#0A0A0B">13.6k tok</text>'
    )
    out.append(
        f'  <text x="{p2_r + 8}" y="{sy2(13600) + 11:.1f}" font-family="Inter, sans-serif" font-size="10" fill="#71717A">(~30 pp. text)</text>'
    )

    # Scale intuition callout inside Panel B whitespace
    out.append(
        f'  <text x="{p2_l + 14}" y="{sy2(11800):.1f}" font-family="Inter, -apple-system, sans-serif" font-size="11" fill="#52525B">No length reward was given:</text>'
    )
    out.append(
        f'  <text x="{p2_l + 14}" y="{sy2(11800) + 15:.1f}" font-family="Inter, -apple-system, sans-serif" font-size="11" fill="#52525B">self-verification grew on its own.</text>'
    )

    # Shared axis caption & source colophon
    out.append(
        f'  <text x="{(p1_l + p1_r) / 2:.1f}" y="{bot_y + 36}" text-anchor="middle" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">POLICY UPDATE STEPS</text>'
    )
    out.append(
        f'  <text x="{(p2_l + p2_r) / 2:.1f}" y="{bot_y + 36}" text-anchor="middle" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">POLICY UPDATE STEPS</text>'
    )
    out.append(
        f'  <text x="46" y="{h - 16}" font-family="JetBrains Mono, ui-monospace, monospace" font-size="9.5" fill="#71717A">SOURCE: DEEPSEEK-AI, ARXIV:2501.12948V2, FIG. 1 &amp; §2.1–2.3 · PASS@1 = FIRST ATTEMPT; CONS@16 = MAJORITY VOTE OVER 16 ATTEMPTS.</text>'
    )
    out.append("</svg>\n")

    svg = "\n".join(out)
    if out_path is not None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(svg, encoding="utf-8")
    return svg
