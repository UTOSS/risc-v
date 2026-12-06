#!/usr/bin/env python3
"""
Render structured metrics diff tables and a compact legend as self-contained
SVGs with explicit light/dark theme variants and embedded Roboto Mono typography.

Every generated SVG has the exact same width (BASE_WIDTH = 800px) and identical
font metrics so GitHub PR comments (which clamp `img { max-width: 100% }` and
strip inline CSS) never shrink wide tables into tiny text:
  - Completely unchanged metric columns are omitted.
  - Long entity / metric labels wrap cleanly onto multiple lines.
  - If a table still has more changed columns than fit in BASE_WIDTH, the
    remaining metric columns are stacked into horizontal bands inside the same
    800px SVG (repeating the leading label column on each band).

Light/dark switching uses GitHub's native `<picture>` element with separate
`-light.svg` and `-dark.svg` files so it respects GitHub's UI theme setting
(not just OS `prefers-color-scheme`).
"""
import base64
import html
import math
import pathlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Shared visual & typographic constants (identical across every SVG)
# ---------------------------------------------------------------------------

BASE_WIDTH = 800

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
MULTI_COL_LABEL_MAX_W = 240.0

HEADER_H_SINGLE = 34.0
HEADER_H_DOUBLE = 46.0
ROW_H_SINGLE = 32.0
ROW_H_DOUBLE = 44.0
TEXT_LINE_H = 16.0
ROW_PAD_Y = 10.0
BAND_GAP = 10.0

TRI_W = 8.4
TRI_H = 6.6
TRI_GAP = 6.0
TRI_GUTTER = TRI_W + TRI_GAP

BADGE_PAD_X = 5.0
BADGE_H = 16.0
BADGE_GAP = 7.0

LEGEND_HEIGHT = 32.0

THEMES: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#ffffff",
        "header-bg": "#f6f8fa",
        "row-alt-bg": "rgba(246, 248, 250, 0.55)",
        "row-added-bg": "rgba(255, 248, 197, 0.48)",
        "row-removed-bg": "rgba(255, 235, 233, 0.42)",
        "row-total-bg": "#f6f8fa",
        "border": "#d0d7de",
        "border-subtle": "#e5e9ee",
        "border-strong": "#afb8c1",
        "text": "#1f2328",
        "text-header": "#57606a",
        "text-muted": "#656d76",
        "good": "#1a7f37",
        "good-soft": "#1a7f37",
        "bad": "#cf222e",
        "bad-soft": "#cf222e",
        "neutral": "#6e7781",
        "neutral-soft": "#6e7781",
        "new-bg": "#fff1e5",
        "new-fg": "#bc4c00",
        "new-border": "#fb8f44",
        "added-bar": "#d4a72c",
    },
    "dark": {
        "bg": "#0d1117",
        "header-bg": "#161b22",
        "row-alt-bg": "rgba(22, 27, 34, 0.55)",
        "row-added-bg": "rgba(187, 128, 9, 0.14)",
        "row-removed-bg": "rgba(248, 81, 73, 0.11)",
        "row-total-bg": "#161b22",
        "border": "#30363d",
        "border-subtle": "#21262d",
        "border-strong": "#484f58",
        "text": "#e6edf3",
        "text-header": "#9198a1",
        "text-muted": "#8b949e",
        "good": "#3fb950",
        "good-soft": "#3fb950",
        "bad": "#f85149",
        "bad-soft": "#f85149",
        "neutral": "#8b949e",
        "neutral-soft": "#8b949e",
        "new-bg": "#3b2300",
        "new-fg": "#f0883e",
        "new-border": "#9e6a03",
        "added-bar": "#d29922",
    },
}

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
    text: str = ""
    is_code: bool = False
    is_bold: bool = False
    is_muted: bool = False
    badge: str = ""  # e.g. "NEW"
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
    text_col_indices: Tuple[int, ...] = (0,)


# ---------------------------------------------------------------------------
# Text wrapping & layout helpers
# ---------------------------------------------------------------------------

def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _text_w(text: str, char_w: float) -> float:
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


def _wrap_text(text: str, max_chars: int) -> List[str]:
    """Wrap a long label/hierarchy path cleanly on natural delimiters."""
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]

    lines: List[str] = []
    rem = text
    while len(rem) > max_chars:
        window = rem[: max_chars + 1]
        # Prefer breaking cleanly after ' / ', space, '.', '$', or '_'
        split_at = -1
        for sep in (" / ", " ", ".", "$", "_"):
            idx = window.rfind(sep)
            if idx >= max(4, max_chars // 3):
                split_at = idx + len(sep)
                break
        if split_at == -1:
            split_at = max_chars
        chunk = rem[:split_at].rstrip()
        rem = rem[split_at:].lstrip()
        if chunk:
            lines.append(chunk)
        else:
            lines.append(rem[:max_chars])
            rem = rem[max_chars:]
    if rem:
        lines.append(rem)
    return lines or [text]


def _cell_natural_width(cell: DiffCell) -> float:
    if cell.kind == "empty":
        return 0.0
    if cell.kind == "text":
        w = _text_w(cell.text, CHAR_W_PRIMARY)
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


def _drop_unchanged_metric_cols(table: TableData) -> TableData:
    """Omit non-text columns where every row cell is empty."""
    text_set = set(table.text_col_indices)
    keep_cols: List[int] = []
    for j in range(len(table.headers)):
        if j in text_set:
            keep_cols.append(j)
            continue
        if any(j < len(r.cells) and r.cells[j].kind != "empty" for r in table.rows):
            keep_cols.append(j)

    if len(keep_cols) == len(table.headers):
        return table

    new_text_indices = tuple(
        new_j for new_j, old_j in enumerate(keep_cols) if old_j in text_set
    )
    new_headers = [table.headers[j] for j in keep_cols]
    new_rows = [
        TableRow(
            cells=[r.cells[j] for j in keep_cols],
            is_added=r.is_added,
            is_removed=r.is_removed,
            is_total=r.is_total,
        )
        for r in table.rows
    ]
    return TableData(
        headers=new_headers,
        rows=new_rows,
        title=table.title,
        text_col_indices=new_text_indices,
    )


def _split_into_bands(table: TableData, target_width: int) -> List[TableData]:
    """Split a wide table into 1+ column bands that each fit inside target_width."""
    text_indices = list(table.text_col_indices)
    text_set = set(text_indices)
    metric_indices = [j for j in range(len(table.headers)) if j not in text_set]

    if not metric_indices:
        return [table]

    # Estimate required width of each column (with wrapped headers for multi-col).
    allow_hdr_wrap = len(table.headers) >= 4
    col_min_w: Dict[int, float] = {}
    for j in range(len(table.headers)):
        hdr_lines = _wrap_header(table.headers[j], allow_hdr_wrap)
        hdr_w = (
            max(_text_w(line, CHAR_W_HEADER) for line in hdr_lines)
            + 2.0 * CELL_PAD_X
        )
        max_cell_w = 0.0
        for row in table.rows:
            if j < len(row.cells):
                cw = _cell_natural_width(row.cells[j])
                if cw > max_cell_w:
                    max_cell_w = cw
        w = max(MIN_COL_WIDTH, hdr_w, max_cell_w)
        if j in text_set and len(metric_indices) >= 2:
            w = min(w, MULTI_COL_LABEL_MAX_W)
        col_min_w[j] = math.ceil(w)

    text_total_w = sum(col_min_w[j] for j in text_indices)
    if text_total_w + sum(col_min_w[j] for j in metric_indices) <= target_width:
        return [table]

    # Greedily pack metric columns into bands fitting within target_width.
    bands_metric_cols: List[List[int]] = []
    cur: List[int] = []
    cur_w = text_total_w
    for j in metric_indices:
        mw = col_min_w[j]
        if cur and cur_w + mw > target_width:
            bands_metric_cols.append(cur)
            cur = [j]
            cur_w = text_total_w + mw
        else:
            cur.append(j)
            cur_w += mw
    if cur:
        bands_metric_cols.append(cur)

    if len(bands_metric_cols) == 1:
        return [table]

    band_tables: List[TableData] = []
    for mcols in bands_metric_cols:
        cols = text_indices + mcols
        band_rows: List[TableRow] = []
        for row in table.rows:
            if any(row.cells[j].kind != "empty" for j in mcols):
                band_rows.append(
                    TableRow(
                        cells=[row.cells[j] for j in cols],
                        is_added=row.is_added,
                        is_removed=row.is_removed,
                        is_total=row.is_total,
                    )
                )
        if not band_rows:
            continue
        band_tables.append(
            TableData(
                headers=[table.headers[j] for j in cols],
                rows=band_rows,
                title=table.title,
                text_col_indices=tuple(range(len(text_indices))),
            )
        )

    return band_tables or [table]


def _layout_band_columns(
    band: TableData, target_width: int
) -> Tuple[List[float], List[List[str]]]:
    """Compute column widths summing strictly to target_width and header lines."""
    ncols = len(band.headers)
    text_set = set(band.text_col_indices)

    def measure(allow_hdr_wrap: bool) -> Tuple[List[float], List[List[str]]]:
        whdrs = [_wrap_header(h, allow_hdr_wrap) for h in band.headers]
        natural: List[float] = []
        for j in range(ncols):
            hdr_w = (
                max(_text_w(line, CHAR_W_HEADER) for line in whdrs[j])
                + 2.0 * CELL_PAD_X
            )
            max_cell_w = 0.0
            for row in band.rows:
                if j < len(row.cells):
                    cw = _cell_natural_width(row.cells[j])
                    if cw > max_cell_w:
                        max_cell_w = cw
            natural.append(max(MIN_COL_WIDTH, hdr_w, max_cell_w))
        return natural, whdrs

    natural, wrapped_headers = measure(False)
    if sum(natural) > target_width and ncols >= 3:
        natural, wrapped_headers = measure(True)

    total_natural = sum(natural)
    if total_natural > target_width:
        # Compress text column(s) first (they wrap cleanly onto multiple lines),
        # leaving metric diff columns uncompressed so numbers never wrap/clip.
        overflow = total_natural - target_width
        text_cols = sorted(text_set)
        text_sum = sum(natural[j] for j in text_cols)
        min_text = 96.0
        reducible = sum(max(0.0, natural[j] - min_text) for j in text_cols)
        if reducible > 0.0:
            take = min(overflow, reducible)
            for j in text_cols:
                room = max(0.0, natural[j] - min_text)
                natural[j] -= take * (room / reducible)
            overflow -= take
        if overflow > 0.0:
            # Extremely rare fallback: distribute remaining trim proportionally
            scale = target_width / sum(natural)
            natural = [w * scale for w in natural]
        int_widths = [float(int(round(w))) for w in natural]
    else:
        extra = target_width - total_natural
        weights: List[float] = []
        for j in range(ncols):
            if j in text_set:
                if len(text_set) >= 2 and j == min(text_set):
                    weights.append(0.8)
                else:
                    weights.append(2.2)
            else:
                weights.append(1.2)
        total_w = sum(weights) or 1.0
        expanded = [natural[j] + extra * (weights[j] / total_w) for j in range(ncols)]
        int_widths = [float(int(round(w))) for w in expanded]

    diff = target_width - int(sum(int_widths))
    if diff != 0:
        target_col = max(text_set) if text_set else 0
        int_widths[target_col] += diff
    return int_widths, wrapped_headers


# ---------------------------------------------------------------------------
# SVG styling & primitive builders
# ---------------------------------------------------------------------------

def _svg_style_block(theme: str) -> str:
    if theme not in THEMES:
        raise ValueError(f"Unknown theme {theme!r}; expected one of {list(THEMES)}")
    pal = THEMES[theme]
    font_face = _load_embedded_font_css()
    vars_css = "\n".join(f"  --{k}: {v};" for k, v in pal.items())
    return f"""<style type="text/css">
{font_face}
:root {{
{vars_css}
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


def _render_band_elements(
    band: TableData,
    band_idx: int,
    y_offset: float,
    width: int,
) -> Tuple[List[str], List[str], float]:
    """Render one horizontal table band at y_offset, returning (defs, elems, height)."""
    ncols = len(band.headers)
    col_widths, wrapped_headers = _layout_band_columns(band, width)
    has_two_line_hdr = any(len(lines) > 1 for lines in wrapped_headers)
    header_h = HEADER_H_DOUBLE if has_two_line_hdr else HEADER_H_SINGLE

    col_x: List[float] = []
    acc = 0.0
    for w in col_widths:
        col_x.append(acc)
        acc += w

    # Pre-wrap text cells and compute per-row heights
    wrapped_row_texts: List[Dict[int, List[str]]] = []
    row_heights: List[float] = []
    for row in band.rows:
        row_wrapped: Dict[int, List[str]] = {}
        max_text_lines = 1
        for j, cell in enumerate(row.cells):
            if cell.kind == "text":
                avail = col_widths[j] - 2.0 * CELL_PAD_X
                badge_extra = (
                    BADGE_GAP + _text_w(cell.badge, CHAR_W_BADGE) + 2.0 * BADGE_PAD_X
                    if cell.badge
                    else 0.0
                )
                max_chars = max(8, int((avail - badge_extra) / CHAR_W_PRIMARY))
                lines = _wrap_text(cell.text, max_chars)
                row_wrapped[j] = lines
                if len(lines) > max_text_lines:
                    max_text_lines = len(lines)
        wrapped_row_texts.append(row_wrapped)
        has_diff = any(c.kind == "diff" for c in row.cells)
        base_h = ROW_H_DOUBLE if has_diff else ROW_H_SINGLE
        text_h = max_text_lines * TEXT_LINE_H + 2.0 * ROW_PAD_Y
        row_heights.append(max(base_h, text_h))

    band_h = header_h + sum(row_heights)
    clip_id = f"tbl-clip-{band_idx}"
    defs = [
        f'<clipPath id="{clip_id}">'
        f'<rect x="0.5" y="{y_offset + 0.5:g}" width="{width - 1}" '
        f'height="{band_h - 1:g}" rx="6"/>'
        f"</clipPath>"
    ]

    parts: List[str] = [
        f'<g clip-path="url(#{clip_id})">',
        f'<rect x="0" y="{y_offset:g}" width="{width}" height="{band_h:g}" fill="var(--bg)"/>',
        f'<rect x="0" y="{y_offset:g}" width="{width}" height="{header_h:g}" fill="var(--header-bg)"/>',
    ]

    # Row backgrounds
    y = y_offset + header_h
    first_total_y: Optional[float] = None
    for idx, (row, rh) in enumerate(zip(band.rows, row_heights)):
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
            f'<line x1="{x:g}" y1="{y_offset:g}" x2="{x:g}" y2="{y_offset + band_h:g}" '
            f'stroke="var(--border-subtle)" stroke-width="1"/>'
        )

    # Header bottom border
    parts.append(
        f'<line x1="0" y1="{y_offset + header_h:g}" x2="{width}" y2="{y_offset + header_h:g}" '
        f'stroke="var(--border)" stroke-width="1"/>'
    )

    # Row horizontal dividers
    y = y_offset + header_h
    for idx, (row, rh) in enumerate(zip(band.rows, row_heights)):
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
    for j, (raw_hdr, hdr_lines) in enumerate(zip(band.headers, wrapped_headers)):
        x = col_x[j] + CELL_PAD_X
        parts.append(f'<g data-header="{_esc(raw_hdr)}">')
        if len(hdr_lines) == 1:
            ty = y_offset + header_h / 2.0 + FONT_HEADER * 0.35
            parts.append(
                f'<text x="{x:.1f}" y="{ty:.1f}" class="hdr-text">'
                f"{_esc(hdr_lines[0])}</text>"
            )
        else:
            ty1 = y_offset + header_h / 2.0 - 3.5
            ty2 = y_offset + header_h / 2.0 + 11.5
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
    y = y_offset + header_h
    for row, rh, row_wrapped in zip(band.rows, row_heights, wrapped_row_texts):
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
                cls_str = " ".join(classes)
                lines = row_wrapped.get(j, [cell.text])
                block_h = len(lines) * TEXT_LINE_H
                top_y = y + (rh - block_h) / 2.0
                for li, line in enumerate(lines):
                    ty = top_y + (li + 0.5) * TEXT_LINE_H + FONT_PRIMARY * 0.32
                    parts.append(
                        f'<text x="{x0:.1f}" y="{ty:.1f}" class="{cls_str}">'
                        f"{_esc(line)}</text>"
                    )
                if cell.badge:
                    last_line = lines[-1]
                    last_center = top_y + (len(lines) - 0.5) * TEXT_LINE_H
                    bx = x0 + _text_w(last_line, CHAR_W_PRIMARY) + BADGE_GAP
                    bw = _text_w(cell.badge, CHAR_W_BADGE) + 2.0 * BADGE_PAD_X
                    by = last_center - BADGE_H / 2.0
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
                mid_y = y + rh / 2.0
                l1_y = mid_y - 3.5
                l2_y = mid_y + 12.5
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
    parts.append(
        f'<rect x="0.5" y="{y_offset + 0.5:g}" width="{width - 1}" '
        f'height="{band_h - 1:g}" rx="6" fill="none" stroke="var(--border)" stroke-width="1"/>'
    )
    return defs, parts, band_h


# ---------------------------------------------------------------------------
# Public SVG renderers
# ---------------------------------------------------------------------------

def render_table_svg(
    table: TableData,
    *,
    theme: str = "light",
    width: int = BASE_WIDTH,
) -> Tuple[str, int, int]:
    """Render a TableData to (svg_xml, width_px, height_px) at exact fixed width."""
    pruned = _drop_unchanged_metric_cols(table)
    bands = _split_into_bands(pruned, width)

    all_defs: List[str] = [_svg_style_block(theme)]
    all_elems: List[str] = []
    y = 0.0
    for idx, band in enumerate(bands):
        if idx > 0:
            y += BAND_GAP
        b_defs, b_elems, b_h = _render_band_elements(band, idx, y, width)
        all_defs.extend(b_defs)
        all_elems.extend(b_elems)
        y += b_h

    height = int(math.ceil(y))
    parts: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" '
            f'data-theme="{theme}" '
            f'role="img" aria-label="{_esc(table.title or "Metrics diff table")}">'
        ),
        "<defs>",
        *all_defs,
        "</defs>",
        *all_elems,
        "</svg>",
    ]
    return "\n".join(parts) + "\n", width, height


def render_legend_svg(
    width: int = BASE_WIDTH,
    *,
    theme: str = "light",
) -> Tuple[str, int, int]:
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
            f'data-theme="{theme}" '
            f'role="img" aria-label="Metrics diff legend">'
        ),
        "<defs>",
        _svg_style_block(theme),
        "</defs>",
        (
            f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
            f'rx="6" fill="var(--header-bg)" stroke="var(--border)" stroke-width="1"/>'
        ),
    ]

    x = 14.0
    for sentiment, label in (("good", "good"), ("bad", "bad"), ("neutral", "neutral")):
        parts.append(_render_triangle(x + TRI_W / 2.0, cy, "up", sentiment))
        x += TRI_W + 2.5
        parts.append(_render_triangle(x + TRI_W / 2.0, cy, "down", sentiment))
        x += TRI_W + 6.0
        parts.append(
            f'<text x="{x:.1f}" y="{ty:.1f}" class="legend-text">{label}</text>'
        )
        x += _text_w(label, CHAR_W_LEGEND) + 16.0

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
    x += _text_w("added", CHAR_W_LEGEND) + 16.0

    parts.append(
        f'<text x="{x:.1f}" y="{ty:.1f}" class="legend-text cell-removed">removed</text>'
    )

    note = "old \u2192 new / \u0394, %\u0394 \u00b7 unchanged omitted"
    parts.append(
        f'<text x="{width - 14:.1f}" y="{ty:.1f}" text-anchor="end" '
        f'class="legend-muted">{_esc(note)}</text>'
    )

    parts.append("</svg>")
    return "\n".join(parts) + "\n", width, height


def render_picture_embed(
    light_src: str,
    dark_src: str,
    width: int,
    height: int,
    alt: str,
) -> str:
    """Return a GitHub-native <picture> snippet that follows GitHub's light/dark theme."""
    return (
        "<picture>"
        f'<source media="(prefers-color-scheme: dark)" srcset="{_esc(dark_src)}">'
        f'<source media="(prefers-color-scheme: light)" srcset="{_esc(light_src)}">'
        f'<img src="{_esc(light_src)}" width="{width}" height="{height}" alt="{_esc(alt)}">'
        "</picture>"
    )
