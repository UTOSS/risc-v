#!/usr/bin/env python3
"""
Render structured metrics diff tables and a compact legend as self-contained
SVGs with adaptive light/dark styling and embedded Roboto Mono typography.

All generated SVGs share identical font metrics, spacing, and a common base
width (BASE_WIDTH). Tables whose natural width fits within BASE_WIDTH expand
cleanly to BASE_WIDTH so tables across flows align edge-to-edge; wider tables
grow to their natural width without shrinking the font so viewers can scroll
them horizontally.
"""
import base64
import html
import math
import pathlib
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple


# ---------------------------------------------------------------------------
# Shared visual & typographic constants (identical across every SVG)
# ---------------------------------------------------------------------------

BASE_WIDTH = 880

FONT_FAMILY = (
    "'Roboto Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, "
    "Consolas, monospace"
)
FONT_HEADER = 12.0
FONT_PRIMARY = 12.5
FONT_SECONDARY = 10.5
FONT_BADGE = 9.5
FONT_LEGEND = 11.5

# Roboto Mono advance width is ~0.600 * font_size; add a small safety margin
# so glyphs never crowd cell borders across renderers.
CHAR_W_HEADER = FONT_HEADER * 0.625
CHAR_W_PRIMARY = FONT_PRIMARY * 0.615
CHAR_W_SECONDARY = FONT_SECONDARY * 0.615
CHAR_W_BADGE = FONT_BADGE * 0.63
CHAR_W_LEGEND = FONT_LEGEND * 0.615

CELL_PAD_X = 12.0
MIN_COL_WIDTH = 56.0

HEADER_H_SINGLE = 34.0
HEADER_H_DOUBLE = 46.0
ROW_H_SINGLE = 32.0
ROW_H_DOUBLE = 44.0

TRI_W = 8.4
TRI_H = 6.6
TRI_GAP = 6.0
TRI_GUTTER = TRI_W + TRI_GAP  # horizontal space reserved before primary text

BADGE_PAD_X = 5.0
BADGE_H = 16.0
BADGE_GAP = 7.0

LEGEND_HEIGHT = 32.0

_FONT_FACE_CACHE: Optional[str] = None


def _load_embedded_font_css() -> str:
    """Return an embedded @font-face rule for vendored Roboto Mono, if present."""
    global _FONT_FACE_CACHE
    if _FONT_FACE_CACHE is not None:
        return _FONT_FACE_CACHE

    font_path = (
        pathlib.Path(__file__).resolve().parents[2]
        / "docs"
        / "fonts"
        / "RobotoMono-latin.woff2"
    )
    if font_path.is_file():
        b64 = base64.b64encode(font_path.read_bytes()).decode("ascii")
        _FONT_FACE_CACHE = (
            "@font-face { "
            "font-family: 'Roboto Mono'; "
            "font-style: normal; "
            "font-weight: 100 700; "
            f"src: url(data:font/woff2;base64,{b64}) format('woff2'); "
            "}"
        )
    else:
        _FONT_FACE_CACHE = ""
    return _FONT_FACE_CACHE


# ---------------------------------------------------------------------------
# Structured table data model
# ---------------------------------------------------------------------------

@dataclass
class DiffCell:
    """Structured content of a single cell in a metrics diff table."""

    kind: str  # "empty" | "text" | "diff" | "status"
    # For kind == "text":
    text: str = ""
    is_code: bool = False
    is_bold: bool = False
    is_muted: bool = False
    badge: str = ""  # e.g. "NEW"
    # For kind in ("diff", "status"):
    old_str: str = ""
    new_str: str = ""
    delta_str: str = ""
    pct_str: str = ""
    sentiment: str = "neutral"  # "good" | "bad" | "neutral"
    trend: str = "none"         # "up" | "down" | "none"
    note: str = ""              # e.g. "local"
    is_removed: bool = False

    def secondary_line(self) -> str:
        if self.kind != "diff":
            return ""
        parts = []
        if self.delta_str:
            parts.append(self.delta_str)
        if self.pct_str:
            parts.append(self.pct_str)
        base = ", ".join(parts)
        if self.note:
            return f"{base} ({self.note})" if base else f"({self.note})"
        return base

    def primary_diff_text(self) -> str:
        return f"{self.old_str} \u2192 {self.new_str}"


@dataclass
class TableRow:
    cells: List[DiffCell]
    is_added: bool = False
    is_removed: bool = False
    is_total: bool = False


@dataclass
class TableData:
    headers: List[str]
    rows: List[TableRow] = field(default_factory=list)
    title: str = ""
    # Column indices that hold category/label text rather than diff metrics.
    text_col_indices: Tuple[int, ...] = (0,)


# ---------------------------------------------------------------------------
# Layout helpers
# ---------------------------------------------------------------------------

def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _text_w(text: str, char_w: float) -> float:
    # Account slightly generously for the arrow glyph U+2192
    arrows = text.count("\u2192")
    return (len(text) - arrows) * char_w + arrows * (char_w * 1.25)


def _wrap_header(header: str, allow_wrap: bool) -> List[str]:
    """Split long multi-word headers into at most 2 balanced lines."""
    if not allow_wrap or len(header) <= 13 or " " not in header:
        return [header]
    words = header.split()
    if len(words) < 2:
        return [header]
    best_split = 1
    best_max = float("inf")
    for i in range(1, len(words)):
        left = " ".join(words[:i])
        right = " ".join(words[i:])
        m = max(len(left), len(right))
        if m < best_max:
            best_max = m
            best_split = i
    return [" ".join(words[:best_split]), " ".join(words[best_split:])]


def _cell_natural_width(cell: DiffCell) -> float:
    if cell.kind == "empty":
        return 0.0
    if cell.kind == "text":
        w = _text_w(cell.text, CHAR_W_PRIMARY)
        if cell.is_code:
            w += 8.0  # slight visual breathing room
        if cell.badge:
            badge_w = _text_w(cell.badge, CHAR_W_BADGE) + 2.0 * BADGE_PAD_X
            w += BADGE_GAP + badge_w
        return w + 2.0 * CELL_PAD_X
    if cell.kind == "diff":
        line1_w = TRI_GUTTER + _text_w(cell.primary_diff_text(), CHAR_W_PRIMARY)
        sec = cell.secondary_line()
        line2_w = (
            TRI_GUTTER + _text_w(sec, CHAR_W_SECONDARY) if sec else 0.0
        )
        return max(line1_w, line2_w) + 2.0 * CELL_PAD_X
    if cell.kind == "status":
        line1_w = TRI_GUTTER + _text_w(cell.primary_diff_text(), CHAR_W_PRIMARY)
        return line1_w + 2.0 * CELL_PAD_X
    return 0.0


def _compute_column_widths(
    table: TableData, wrapped_headers: List[List[str]]
) -> Tuple[List[float], int]:
    ncols = len(table.headers)
    natural: List[float] = []
    has_data: List[bool] = [False] * ncols

    for j in range(ncols):
        hdr_w = (
            max(_text_w(line, CHAR_W_HEADER) for line in wrapped_headers[j])
            + 2.0 * CELL_PAD_X
        )
        max_cell_w = 0.0
        for row in table.rows:
            if j < len(row.cells):
                cw = _cell_natural_width(row.cells[j])
                if cw > 0.0:
                    has_data[j] = True
                if cw > max_cell_w:
                    max_cell_w = cw
        natural.append(max(MIN_COL_WIDTH, hdr_w, max_cell_w))

    total_natural = sum(natural)
    if total_natural >= BASE_WIDTH:
        # Round up each column cleanly to integer pixels
        widths = [float(math.ceil(w)) for w in natural]
        return widths, int(sum(widths))

    # Expand cleanly to exact BASE_WIDTH so standard tables align across flows.
    extra = BASE_WIDTH - total_natural
    text_set = set(table.text_col_indices)

    weights: List[float] = []
    for j in range(ncols):
        if j in text_set:
            # For 3-col (Category, Metric, Diff), give primary label col more weight
            # than the leading Category column.
            if len(text_set) >= 2 and j == min(text_set):
                weights.append(0.8)
            else:
                weights.append(2.2)
        elif has_data[j]:
            weights.append(1.2)
        else:
            weights.append(0.25)

    total_w = sum(weights) or 1.0
    expanded = [natural[j] + extra * (weights[j] / total_w) for j in range(ncols)]
    int_widths = [float(int(round(w))) for w in expanded]
    # Absorb any +-1px rounding residual into the widest text column
    diff = BASE_WIDTH - int(sum(int_widths))
    if diff != 0:
        target_col = max(text_set) if text_set else 0
        int_widths[target_col] += diff
    return int_widths, BASE_WIDTH


# ---------------------------------------------------------------------------
# SVG styling & primitive builders
# ---------------------------------------------------------------------------

def _svg_style_block() -> str:
    font_face = _load_embedded_font_css()
    return f"""<style type="text/css">
{font_face}
:root {{
  --bg: #ffffff;
  --header-bg: #f6f8fa;
  --row-alt-bg: rgba(246, 248, 250, 0.55);
  --row-added-bg: rgba(255, 248, 197, 0.48);
  --row-removed-bg: rgba(255, 235, 233, 0.42);
  --row-total-bg: #f6f8fa;
  --border: #d0d7de;
  --border-subtle: #e5e9ee;
  --border-strong: #afb8c1;
  --text: #1f2328;
  --text-header: #57606a;
  --text-muted: #656d76;
  --good: #1a7f37;
  --good-soft: #1a7f37;
  --bad: #cf222e;
  --bad-soft: #cf222e;
  --neutral: #6e7781;
  --neutral-soft: #6e7781;
  --new-bg: #fff1e5;
  --new-fg: #bc4c00;
  --new-border: #fb8f44;
  --added-bar: #d4a72c;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #0d1117;
    --header-bg: #161b22;
    --row-alt-bg: rgba(22, 27, 34, 0.55);
    --row-added-bg: rgba(187, 128, 9, 0.14);
    --row-removed-bg: rgba(248, 81, 73, 0.11);
    --row-total-bg: #161b22;
    --border: #30363d;
    --border-subtle: #21262d;
    --border-strong: #484f58;
    --text: #e6edf3;
    --text-header: #9198a1;
    --text-muted: #8b949e;
    --good: #3fb950;
    --good-soft: #3fb950;
    --bad: #f85149;
    --bad-soft: #f85149;
    --neutral: #8b949e;
    --neutral-soft: #8b949e;
    --new-bg: #3b2300;
    --new-fg: #f0883e;
    --new-border: #9e6a03;
    --added-bar: #d29922;
  }}
}}
text {{
  font-family: {FONT_FAMILY};
  fill: var(--text);
}}
.hdr-text {{
  font-size: {FONT_HEADER:g}px;
  font-weight: 600;
  fill: var(--text-header);
}}
.cell-primary {{
  font-size: {FONT_PRIMARY:g}px;
  font-weight: 400;
  fill: var(--text);
}}
.cell-bold {{
  font-weight: 600;
}}
.cell-muted {{
  fill: var(--text-muted);
}}
.cell-removed {{
  text-decoration: line-through;
  opacity: 0.72;
}}
.arrow {{
  fill: var(--text-muted);
}}
.cell-secondary {{
  font-size: {FONT_SECONDARY:g}px;
  font-weight: 400;
  opacity: 0.88;
}}
.sec-good {{ fill: var(--good-soft); }}
.sec-bad {{ fill: var(--bad-soft); }}
.sec-neutral {{ fill: var(--neutral-soft); }}
.tri-good {{ fill: var(--good); }}
.tri-bad {{ fill: var(--bad); }}
.tri-neutral {{ fill: var(--neutral); }}
.badge-rect {{
  fill: var(--new-bg);
  stroke: var(--new-border);
  stroke-width: 1;
}}
.badge-text {{
  font-size: {FONT_BADGE:g}px;
  font-weight: 600;
  fill: var(--new-fg);
}}
.legend-text {{
  font-size: {FONT_LEGEND:g}px;
  fill: var(--text);
}}
.legend-muted {{
  font-size: {FONT_LEGEND:g}px;
  fill: var(--text-muted);
}}
</style>"""


def _render_triangle(cx: float, cy: float, trend: str, sentiment: str) -> str:
    """Render an up/down triangle polygon or neutral dot."""
    cls = f"tri-{sentiment}"
    if trend == "up":
        half_w = TRI_W / 2.0
        half_h = TRI_H / 2.0
        pts = (
            f"{cx:.2f},{cy - half_h:.2f} "
            f"{cx + half_w:.2f},{cy + half_h:.2f} "
            f"{cx - half_w:.2f},{cy + half_h:.2f}"
        )
        return (
            f'<polygon points="{pts}" class="{cls}" '
            f'data-sentiment="{sentiment}" data-direction="up"/>'
        )
    if trend == "down":
        half_w = TRI_W / 2.0
        half_h = TRI_H / 2.0
        pts = (
            f"{cx - half_w:.2f},{cy - half_h:.2f} "
            f"{cx + half_w:.2f},{cy - half_h:.2f} "
            f"{cx:.2f},{cy + half_h:.2f}"
        )
        return (
            f'<polygon points="{pts}" class="{cls}" '
            f'data-sentiment="{sentiment}" data-direction="down"/>'
        )
    return (
        f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="2.8" class="{cls}" '
        f'data-sentiment="{sentiment}" data-direction="none"/>'
    )


# ---------------------------------------------------------------------------
# Public SVG renderers
# ---------------------------------------------------------------------------

def render_table_svg(table: TableData) -> Tuple[str, int, int]:
    """Render a TableData to (svg_xml, width_px, height_px)."""
    ncols = len(table.headers)
    single_headers = [[h] for h in table.headers]
    _, unwrapped_w = _compute_column_widths(table, single_headers)
    if ncols >= 4 and unwrapped_w > BASE_WIDTH:
        wrapped_headers = [_wrap_header(h, True) for h in table.headers]
    else:
        wrapped_headers = single_headers
    has_two_line_hdr = any(len(lines) > 1 for lines in wrapped_headers)
    header_h = HEADER_H_DOUBLE if has_two_line_hdr else HEADER_H_SINGLE

    col_widths, width = _compute_column_widths(table, wrapped_headers)
    col_x: List[float] = []
    acc = 0.0
    for w in col_widths:
        col_x.append(acc)
        acc += w

    row_heights: List[float] = []
    for row in table.rows:
        has_two_line = any(c.kind == "diff" for c in row.cells)
        row_heights.append(ROW_H_DOUBLE if has_two_line else ROW_H_SINGLE)

    height = int(math.ceil(header_h + sum(row_heights)))
    clip_id = "tbl-clip"

    parts: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" '
            f'style="color-scheme: light dark;" '
            f'role="img" aria-label="{_esc(table.title or "Metrics diff table")}">'
        ),
        "<defs>",
        _svg_style_block(),
        f'<clipPath id="{clip_id}">'
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="6"/>'
        f"</clipPath>",
        "</defs>",
        f'<g clip-path="url(#{clip_id})">',
        # Outer card background
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="var(--bg)"/>',
        # Header background
        f'<rect x="0" y="0" width="{width}" height="{header_h:g}" fill="var(--header-bg)"/>',
    ]

    # Row backgrounds
    y = header_h
    first_total_y: Optional[float] = None
    for idx, (row, rh) in enumerate(zip(table.rows, row_heights)):
        if row.is_total and first_total_y is None:
            first_total_y = y
        if row.is_removed:
            parts.append(
                f'<rect x="0" y="{y:g}" width="{width}" height="{rh:g}" '
                f'fill="var(--row-removed-bg)"/>'
            )
        elif row.is_added:
            parts.append(
                f'<rect x="0" y="{y:g}" width="{width}" height="{rh:g}" '
                f'fill="var(--row-added-bg)"/>'
            )
            parts.append(
                f'<rect x="0" y="{y:g}" width="3" height="{rh:g}" '
                f'fill="var(--added-bar)"/>'
            )
        elif row.is_total:
            parts.append(
                f'<rect x="0" y="{y:g}" width="{width}" height="{rh:g}" '
                f'fill="var(--row-total-bg)"/>'
            )
        elif idx % 2 == 1:
            parts.append(
                f'<rect x="0" y="{y:g}" width="{width}" height="{rh:g}" '
                f'fill="var(--row-alt-bg)"/>'
            )
        y += rh

    # Vertical subtle column dividers
    for j in range(1, ncols):
        x = col_x[j]
        parts.append(
            f'<line x1="{x:g}" y1="0" x2="{x:g}" y2="{height}" '
            f'stroke="var(--border-subtle)" stroke-width="1"/>'
        )

    # Header bottom border
    parts.append(
        f'<line x1="0" y1="{header_h:g}" x2="{width}" y2="{header_h:g}" '
        f'stroke="var(--border)" stroke-width="1"/>'
    )

    # Row horizontal dividers
    y = header_h
    for idx, (row, rh) in enumerate(zip(table.rows, row_heights)):
        if idx > 0:
            is_total_sep = (first_total_y is not None and y == first_total_y)
            stroke = "var(--border-strong)" if is_total_sep else "var(--border-subtle)"
            sw = "1.5" if is_total_sep else "1"
            parts.append(
                f'<line x1="0" y1="{y:g}" x2="{width}" y2="{y:g}" '
                f'stroke="{stroke}" stroke-width="{sw}"/>'
            )
        y += rh

    # Header text
    for j, (raw_hdr, hdr_lines) in enumerate(zip(table.headers, wrapped_headers)):
        x = col_x[j] + CELL_PAD_X
        parts.append(f'<g data-header="{_esc(raw_hdr)}">')
        if len(hdr_lines) == 1:
            ty = header_h / 2.0 + FONT_HEADER * 0.35
            parts.append(
                f'<text x="{x:.1f}" y="{ty:.1f}" class="hdr-text">'
                f"{_esc(hdr_lines[0])}</text>"
            )
        else:
            ty1 = header_h / 2.0 - 3.5
            ty2 = header_h / 2.0 + 11.5
            parts.append(
                f'<text x="{x:.1f}" y="{ty1:.1f}" class="hdr-text">'
                f"{_esc(hdr_lines[0])}</text>"
            )
            parts.append(
                f'<text x="{x:.1f}" y="{ty2:.1f}" class="hdr-text">'
                f"{_esc(hdr_lines[1])}</text>"
            )
        parts.append("</g>")

    # Data cells
    y = header_h
    for row, rh in zip(table.rows, row_heights):
        for j, cell in enumerate(row.cells):
            if cell.kind == "empty":
                continue
            x0 = col_x[j] + CELL_PAD_X
            removed = row.is_removed or cell.is_removed

            if cell.kind == "text":
                classes = ["cell-primary"]
                if cell.is_bold or row.is_total:
                    classes.append("cell-bold")
                if cell.is_muted:
                    classes.append("cell-muted")
                if removed:
                    classes.append("cell-removed")
                ty = y + rh / 2.0 + FONT_PRIMARY * 0.34
                parts.append(
                    f'<text x="{x0:.1f}" y="{ty:.1f}" class="{" ".join(classes)}">'
                    f"{_esc(cell.text)}</text>"
                )
                if cell.badge:
                    bx = x0 + _text_w(cell.text, CHAR_W_PRIMARY) + BADGE_GAP
                    bw = _text_w(cell.badge, CHAR_W_BADGE) + 2.0 * BADGE_PAD_X
                    by = y + (rh - BADGE_H) / 2.0
                    bty = by + BADGE_H / 2.0 + FONT_BADGE * 0.34
                    parts.append(
                        f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" '
                        f'height="{BADGE_H:g}" rx="3.5" class="badge-rect"/>'
                    )
                    parts.append(
                        f'<text x="{bx + BADGE_PAD_X:.1f}" y="{bty:.1f}" '
                        f'class="badge-text">{_esc(cell.badge)}</text>'
                    )

            elif cell.kind == "diff":
                l1_y = y + 18.5
                tri_cx = x0 + TRI_W / 2.0
                tri_cy = l1_y - 4.3
                parts.append(
                    _render_triangle(tri_cx, tri_cy, cell.trend, cell.sentiment)
                )
                tx = x0 + TRI_GUTTER
                l1_classes = ["cell-primary"]
                if row.is_total:
                    l1_classes.append("cell-bold")
                if removed:
                    l1_classes.append("cell-removed")
                parts.append(
                    f'<text x="{tx:.1f}" y="{l1_y:.1f}" class="{" ".join(l1_classes)}">'
                    f'{_esc(cell.old_str)} <tspan class="arrow">\u2192</tspan> '
                    f"{_esc(cell.new_str)}</text>"
                )
                sec = cell.secondary_line()
                if sec:
                    l2_y = y + 34.5
                    l2_classes = ["cell-secondary", f"sec-{cell.sentiment}"]
                    if removed:
                        l2_classes.append("cell-removed")
                    parts.append(
                        f'<text x="{tx:.1f}" y="{l2_y:.1f}" class="{" ".join(l2_classes)}">'
                        f"{_esc(sec)}</text>"
                    )

            elif cell.kind == "status":
                ty = y + rh / 2.0 + FONT_PRIMARY * 0.34
                tri_cx = x0 + TRI_W / 2.0
                tri_cy = ty - 4.3
                parts.append(
                    _render_triangle(tri_cx, tri_cy, cell.trend, cell.sentiment)
                )
                tx = x0 + TRI_GUTTER
                s_classes = ["cell-primary"]
                if row.is_total:
                    s_classes.append("cell-bold")
                if removed:
                    s_classes.append("cell-removed")
                parts.append(
                    f'<text x="{tx:.1f}" y="{ty:.1f}" class="{" ".join(s_classes)}">'
                    f'{_esc(cell.old_str)} <tspan class="arrow">\u2192</tspan> '
                    f"{_esc(cell.new_str)}</text>"
                )

        y += rh

    parts.append("</g>")
    # Crisp outer border stroke drawn over clipped content
    parts.append(
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
        f'rx="6" fill="none" stroke="var(--border)" stroke-width="1"/>'
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n", width, height


def render_legend_svg(width: int = BASE_WIDTH) -> Tuple[str, int, int]:
    """Render a compact, single-row legend bar matching table width & typography."""
    height = int(LEGEND_HEIGHT)
    cy = height / 2.0
    ty = cy + FONT_LEGEND * 0.34

    parts: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" '
            f'style="color-scheme: light dark;" '
            f'role="img" aria-label="Metrics diff legend">'
        ),
        "<defs>",
        _svg_style_block(),
        "</defs>",
        (
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
            f'rx="6" fill="var(--header-bg)" stroke="var(--border)" stroke-width="1"/>'
        ),
    ]

    x = 14.0
    # Good (up/down green triangles)
    for sentiment, label in (("good", "good"), ("bad", "bad"), ("neutral", "neutral")):
        parts.append(_render_triangle(x + TRI_W / 2.0, cy, "up", sentiment))
        x += TRI_W + 2.5
        parts.append(_render_triangle(x + TRI_W / 2.0, cy, "down", sentiment))
        x += TRI_W + 6.0
        parts.append(
            f'<text x="{x:.1f}" y="{ty:.1f}" class="legend-text">{label}</text>'
        )
        x += _text_w(label, CHAR_W_LEGEND) + 18.0

    # Added pill
    bw = _text_w("NEW", CHAR_W_BADGE) + 2.0 * BADGE_PAD_X
    by = (height - BADGE_H) / 2.0
    bty = by + BADGE_H / 2.0 + FONT_BADGE * 0.34
    parts.append(
        f'<rect x="{x:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{BADGE_H:g}" '
        f'rx="3.5" class="badge-rect"/>'
    )
    parts.append(
        f'<text x="{x + BADGE_PAD_X:.1f}" y="{bty:.1f}" class="badge-text">NEW</text>'
    )
    x += bw + 6.0
    parts.append(f'<text x="{x:.1f}" y="{ty:.1f}" class="legend-text">added</text>')
    x += _text_w("added", CHAR_W_LEGEND) + 18.0

    # Removed strikethrough
    parts.append(
        f'<text x="{x:.1f}" y="{ty:.1f}" class="legend-text cell-removed">removed</text>'
    )

    # Right-aligned concise note
    note = "old \u2192 new / \u0394, %\u0394 \u00b7 unchanged omitted"
    parts.append(
        f'<text x="{width - 14:.1f}" y="{ty:.1f}" text-anchor="end" '
        f'class="legend-muted">{_esc(note)}</text>'
    )

    parts.append("</svg>")
    return "\n".join(parts) + "\n", width, height


def render_svg_embed(src: str, width: int, height: int, alt: str) -> str:
    """Return an HTML/Markdown snippet displaying the SVG at 1:1 scale with overflow."""
    return (
        '<div style="overflow-x: auto">'
        f'<img src="{_esc(src)}" width="{width}" height="{height}" '
        f'style="max-width: none" alt="{_esc(alt)}">'
        "</div>"
    )
