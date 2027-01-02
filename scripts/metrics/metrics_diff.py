#!/usr/bin/env python3
"""
Parse synthesis, hardening, PnR, and benchmark metric reports, produce
structured SVG diff tables with collapsible full text reports, and aggregate
per-config reports into a single Markdown summary with sibling SVGs (used
identically by CI and local `make metrics-diff`).
"""
import argparse
import csv
import math
import os
import re
import shutil
import sys
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple, Union

import svg_table
from svg_table import DiffCell, TableData, TableRow


# ---------------------------------------------------------------------------
# Formatting & structured diff helpers
# ---------------------------------------------------------------------------

@dataclass
class ColSpec:
    key: str
    header: str
    direction: str  # "lower", "higher", "abs_lower", "neutral"
    decimals: int   # 0 for int, >0 for fixed-point float


def format_num(value: float, decimals: int) -> str:
    if decimals == 0:
        return f"{int(round(value)):,}"
    if abs(value) < 0.5 * (10 ** (-decimals)):
        value = 0.0
    return f"{value:,.{decimals}f}"


def format_signed_num(value: float, decimals: int) -> str:
    if decimals == 0:
        iv = int(round(value))
        return f"{iv:+,}"
    if abs(value) < 0.5 * (10 ** (-decimals)):
        value = 0.0
    return f"{value:+,.{decimals}f}"


def is_changed(old: float, new: float, decimals: int) -> bool:
    eps = 0.5 * (10 ** (-decimals)) if decimals > 0 else 0.5
    return abs(new - old) >= eps - 1e-12


def compute_sentiment_and_trend(
    old: float, new: float, direction: str
) -> Tuple[str, str]:
    """Return (sentiment, trend) for a numeric change.

    trend: "up" if new > old, "down" if new < old, else "none".
    sentiment: "good" | "bad" | "neutral" based on metric direction.
    """
    if new > old:
        trend = "up"
    elif new < old:
        trend = "down"
    else:
        trend = "none"

    if direction == "neutral" or trend == "none":
        return "neutral", trend
    if direction == "lower":
        return ("good" if new < old else "bad"), trend
    if direction == "higher":
        return ("good" if new > old else "bad"), trend
    if direction == "abs_lower":
        if math.isclose(abs(new), abs(old), rel_tol=0.0, abs_tol=1e-12):
            return "neutral", trend
        return ("good" if abs(new) < abs(old) else "bad"), trend
    return "neutral", trend


def make_diff_cell(
    old: Optional[float],
    new: Optional[float],
    direction: str,
    decimals: int,
    *,
    is_added: bool = False,
    is_removed: bool = False,
    note: str = "",
) -> DiffCell:
    """Build a structured DiffCell, or an empty DiffCell if unchanged."""
    if old is None and new is None:
        return DiffCell(kind="empty")
    old_val = 0.0 if old is None else old
    new_val = 0.0 if new is None else new

    if not is_changed(old_val, new_val, decimals):
        return DiffCell(kind="empty")

    delta = new_val - old_val
    sentiment, trend = compute_sentiment_and_trend(old_val, new_val, direction)
    old_s = format_num(old_val, decimals)
    new_s = format_num(new_val, decimals)
    delta_s = format_signed_num(delta, decimals)

    if abs(old_val) < 1e-12:
        pct_s = "new" if is_added else "N/A"
    else:
        pct = (delta / abs(old_val)) * 100.0
        pct_s = f"{pct:+.2f}%"

    return DiffCell(
        kind="diff",
        old_str=old_s,
        new_str=new_s,
        delta_str=delta_s,
        pct_str=pct_s,
        sentiment=sentiment,
        trend=trend,
        note=note,
        is_removed=is_removed,
    )


def make_text_cell(
    text: str,
    *,
    is_code: bool = False,
    is_bold: bool = False,
    is_muted: bool = False,
    is_added: bool = False,
    is_removed: bool = False,
) -> DiffCell:
    return DiffCell(
        kind="text",
        text=text,
        is_code=is_code,
        is_bold=is_bold,
        is_muted=is_muted,
        badge="NEW" if is_added else "",
        is_removed=is_removed,
    )


def make_status_cell(
    old_s: Optional[str],
    new_s: Optional[str],
    *,
    is_removed: bool = False,
) -> DiffCell:
    if old_s == new_s or (old_s is None and new_s is None):
        return DiffCell(kind="empty")
    o = old_s or "n/a"
    n = new_s or "n/a"
    sentiment = "neutral"
    trend = "none"
    if o != "PASS" and n == "PASS":
        sentiment, trend = "good", "up"
    elif o == "PASS" and n != "PASS":
        sentiment, trend = "bad", "down"
    else:
        mo = re.match(r"^(\d+)/(\d+)$", o)
        mn = re.match(r"^(\d+)/(\d+)$", n)
        if mo and mn:
            if int(mn.group(1)) > int(mo.group(1)):
                sentiment, trend = "good", "up"
            elif int(mn.group(1)) < int(mo.group(1)):
                sentiment, trend = "bad", "down"
    return DiffCell(
        kind="status",
        old_str=o,
        new_str=n,
        sentiment=sentiment,
        trend=trend,
        is_removed=is_removed,
    )


def make_raw_status_cell(
    old_s: str,
    new_s: str,
    *,
    is_removed: bool = False,
) -> DiffCell:
    if old_s == new_s:
        return DiffCell(kind="empty")
    return DiffCell(
        kind="status",
        old_str=old_s,
        new_str=new_s,
        sentiment="neutral",
        trend="none",
        is_removed=is_removed,
    )


def render_tables_to_blocks(
    tables: List[Tuple[str, TableData]],
    svg_dir: Optional[str],
) -> List[str]:
    """Render structured tables to light/dark SVG pairs and return <picture> snippets."""
    blocks: List[str] = []
    for svg_name, table in tables:
        stem, ext = os.path.splitext(svg_name)
        light_name = f"{stem}-light{ext or '.svg'}"
        dark_name = f"{stem}-dark{ext or '.svg'}"
        light_xml, width, height = svg_table.render_table_svg(table, theme="light")
        dark_xml, _, _ = svg_table.render_table_svg(table, theme="dark")
        if svg_dir is not None:
            write_file(os.path.join(svg_dir, light_name), light_xml)
            write_file(os.path.join(svg_dir, dark_name), dark_xml)
        blocks.append(
            svg_table.render_picture_embed(
                light_name, dark_name, width, height, table.title or svg_name
            )
        )
    return blocks


def render_full_report_text_details(title: str, raw_text: str) -> str:
    raw_text = raw_text.strip("\n")
    if not raw_text:
        return ""
    return (
        "\n<!-- FULL_REPORT_START -->\n"
        "<details>\n"
        f"<summary>Full report: {title}</summary>\n\n"
        "```text\n"
        f"{raw_text}\n"
        "```\n\n"
        "</details>\n"
        "<!-- FULL_REPORT_END -->\n"
    )


def render_full_report_details(title: str, raw_path: Optional[str]) -> str:
    if not raw_path or not os.path.isfile(raw_path):
        return ""
    with open(raw_path, "r", encoding="utf-8", errors="replace") as f:
        raw_lines = [line.rstrip() for line in f.read().splitlines()]
    return render_full_report_text_details(title, "\n".join(raw_lines))


_SEED_DIR_RE = re.compile(r"^(?:.*-)?seed-(\d+)$")

SeedPathsInput = Union[None, str, Sequence[Union[str, Tuple[str, str]]]]


def resolve_report_paths(
    report_dir: Optional[str], relpath: str
) -> List[Tuple[str, str]]:
    """Discover one or more (seed_label, file_path) pairs under report_dir.

    Supports both multi-seed layout (`<dir>/seed-1/<relpath>`, ...) and
    single-run flat layout (`<dir>/<relpath>`). Returns paths sorted numerically
    by seed number.
    """
    if not report_dir or not os.path.isdir(report_dir):
        return []

    seeded: List[Tuple[int, str, str]] = []
    for entry in os.listdir(report_dir):
        full = os.path.join(report_dir, entry)
        if not os.path.isdir(full):
            continue
        m = _SEED_DIR_RE.match(entry)
        if not m:
            continue
        candidate = os.path.join(full, relpath)
        if os.path.isfile(candidate):
            seed_num = int(m.group(1))
            seeded.append((seed_num, f"seed-{seed_num}", candidate))

    if seeded:
        seeded.sort(key=lambda item: item[0])
        return [(label, path) for _, label, path in seeded]

    flat = os.path.join(report_dir, relpath)
    if os.path.isfile(flat):
        return [("seed-1", flat)]

    return []


def _normalize_seed_paths(paths_input: SeedPathsInput) -> List[Tuple[str, str]]:
    if not paths_input:
        return []
    if isinstance(paths_input, str):
        return [("seed-1", paths_input)] if os.path.isfile(paths_input) else []
    out: List[Tuple[str, str]] = []
    for idx, item in enumerate(paths_input, start=1):
        if isinstance(item, tuple):
            label, path = item
        else:
            label, path = f"seed-{idx}", item
        if path and os.path.isfile(path):
            out.append((label, path))
    return out


def format_seed_note(base_count: int, pr_count: int) -> str:
    """Return a short italic note when comparing multi-seed averages, else ''."""
    if base_count <= 1 and pr_count <= 1:
        return ""
    if base_count == 0:
        return f"*Averaged across {pr_count} seeds*" if pr_count > 1 else ""
    if base_count == pr_count:
        return f"*Averaged across {pr_count} seeds*"
    b_lbl = f"{base_count} seed" if base_count == 1 else f"{base_count} seeds"
    p_lbl = f"{pr_count} seed" if pr_count == 1 else f"{pr_count} seeds"
    return f"*Averaged across seeds (base: {b_lbl}, PR: {p_lbl})*"


def format_fixed_table(headers: List[str], rows: List[List[str]], left_cols: Tuple[int, ...] = (0,)) -> str:
    """Format a clean fixed-width ASCII table for full-report details blocks."""
    widths = [len(h) for h in headers]
    for r in rows:
        for i, cell in enumerate(r):
            if i < len(widths):
                widths[i] = max(widths[i], len(cell))
    left_set = set(left_cols)

    def _fmt_row(cells: List[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            w = widths[i]
            parts.append(f"{cell:<{w}}" if i in left_set else f"{cell:>{w}}")
        return " | ".join(parts)

    sep = "-+-".join("-" * w for w in widths)
    lines = [_fmt_row(headers), sep]
    lines.extend(_fmt_row(r) for r in rows)
    return "\n".join(lines)


def render_section_output(
    body_blocks: List[str],
    title: str,
    raw_pr_path: Optional[str],
    *,
    has_baseline: bool,
    has_pr: bool,
    seed_note: str = "",
    full_report_text: Optional[str] = None,
) -> str:
    if not has_pr:
        return "*Report not generated*\n"
    parts: List[str] = []
    if seed_note:
        parts.append(seed_note)
    if not has_baseline:
        parts.append("*No baseline available*")
    elif not body_blocks:
        parts.append("*No changes detected*")
    else:
        parts.extend(body_blocks)
    if full_report_text is not None:
        details = render_full_report_text_details(title, full_report_text)
    else:
        details = render_full_report_details(title, raw_pr_path)
    out = "\n\n".join(parts) + "\n"
    if details:
        out += details
    return out


# ---------------------------------------------------------------------------
# Generic multi-column table diff
# ---------------------------------------------------------------------------

def diff_table_rows(
    base_rows: "OrderedDict[str, Dict[str, float]]",
    pr_rows: "OrderedDict[str, Dict[str, float]]",
    col_specs: List[ColSpec],
    *,
    key_header: str,
    title: str = "",
    code_labels: bool = False,
    total_keys: Tuple[str, ...] = (),
    row_direction_override=None,
    pin_last_keys: Tuple[str, ...] = (),
) -> Optional[TableData]:
    """Diff two OrderedDicts of {row_key: {col_key: float}} into a TableData."""
    all_keys: List[str] = []
    seen = set()
    for src in (pr_rows, base_rows):
        for k in src:
            if k not in seen and k not in pin_last_keys:
                seen.add(k)
                all_keys.append(k)
    for k in pin_last_keys:
        if k in pr_rows or k in base_rows:
            all_keys.append(k)

    total_set = set(total_keys) | set(pin_last_keys)
    table_rows: List[TableRow] = []

    for k in all_keys:
        in_base = k in base_rows
        in_pr = k in pr_rows
        is_added = not in_base and in_pr
        is_removed = in_base and not in_pr
        is_total = k in total_set
        b_vals = base_rows.get(k, {})
        p_vals = pr_rows.get(k, {})

        cells: List[DiffCell] = []
        any_changed = False
        for spec in col_specs:
            direction = spec.direction
            if row_direction_override is not None:
                direction = row_direction_override(k, spec)
            cell = make_diff_cell(
                b_vals.get(spec.key) if in_base else 0.0,
                p_vals.get(spec.key) if in_pr else 0.0,
                direction,
                spec.decimals,
                is_added=is_added,
                is_removed=is_removed,
            )
            if cell.kind != "empty":
                any_changed = True
            cells.append(cell)

        if not any_changed:
            continue

        label_cell = make_text_cell(
            k,
            is_code=code_labels and not is_total,
            is_bold=is_total,
            is_added=is_added,
            is_removed=is_removed,
        )
        table_rows.append(
            TableRow(
                cells=[label_cell] + cells,
                is_added=is_added,
                is_removed=is_removed,
                is_total=is_total,
            )
        )

    if not table_rows:
        return None

    headers = [key_header] + [s.header for s in col_specs]
    return TableData(headers=headers, rows=table_rows, title=title, text_col_indices=(0,))


# ---------------------------------------------------------------------------
# Parsers & per-report diff builders
# ---------------------------------------------------------------------------

FIT_SUMMARY_SKIP_KEYS = {
    "Fitter Status",
    "Quartus Prime Version",
    "Revision Name",
    "Top-level Entity Name",
    "Family",
    "Device",
    "Timing Models",
}


def parse_fit_summary(path: str) -> "OrderedDict[str, Tuple[float, int]]":
    metrics: "OrderedDict[str, Tuple[float, int]]" = OrderedDict()
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not key or key in FIT_SUMMARY_SKIP_KEYS:
                continue
            m = re.match(r"^([+-]?[\d,]+(?:\.(\d+))?)", val)
            if not m:
                continue
            num_str = m.group(1).replace(",", "")
            decimals = len(m.group(2)) if m.group(2) else 0
            metrics[key] = (float(num_str), decimals)
    return metrics


def average_fit_summary(
    seed_paths: List[Tuple[str, str]],
) -> Tuple[
    "OrderedDict[str, Tuple[float, int]]",
    List[Tuple[str, "OrderedDict[str, Tuple[float, int]]"]],
]:
    parsed: List[Tuple[str, "OrderedDict[str, Tuple[float, int]]"]] = [
        (lbl, parse_fit_summary(p)) for lbl, p in seed_paths
    ]
    n = len(parsed)
    all_keys = list(OrderedDict.fromkeys(k for _, m in parsed for k in m.keys()))
    avg: "OrderedDict[str, Tuple[float, int]]" = OrderedDict()
    for k in all_keys:
        vals = [m[k][0] if k in m else 0.0 for _, m in parsed]
        dec = max((m[k][1] for _, m in parsed if k in m), default=0)
        avg[k] = (sum(vals) / n, dec)
    return avg, parsed


def _format_fit_summary_multi_report(
    avg_m: "OrderedDict[str, Tuple[float, int]]",
    parsed: List[Tuple[str, "OrderedDict[str, Tuple[float, int]]"]],
) -> str:
    seed_labels = [lbl for lbl, _ in parsed]
    headers = ["Metric", "Mean", "Min", "Max"] + seed_labels
    rows: List[List[str]] = []
    for k, (mean_val, base_dec) in avg_m.items():
        mean_dec = max(base_dec, 1)
        seed_vals = [m[k][0] if k in m else 0.0 for _, m in parsed]
        row = [
            k,
            format_num(mean_val, mean_dec),
            format_num(min(seed_vals), base_dec),
            format_num(max(seed_vals), base_dec),
        ] + [format_num(v, base_dec) for v in seed_vals]
        rows.append(row)
    return (
        f"PR Fitter Summary across {len(parsed)} seeds:\n\n"
        + format_fixed_table(headers, rows, left_cols=(0,))
    )


def diff_fit_summary(
    base_path: SeedPathsInput,
    pr_path: SeedPathsInput,
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "fitter_summary",
) -> str:
    base_list = _normalize_seed_paths(base_path)
    pr_list = _normalize_seed_paths(pr_path)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    multi_seed = len(base_list) > 1 or len(pr_list) > 1
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_m, pr_parsed = average_fit_summary(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_fit_summary_multi_report(pr_m, pr_parsed)

    if has_pr and has_base:
        base_m, _ = average_fit_summary(base_list)
        all_keys = list(OrderedDict.fromkeys(list(pr_m.keys()) + list(base_m.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            in_base = k in base_m
            in_pr = k in pr_m
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            b_val, b_dec = base_m.get(k, (None, 0))
            p_val, p_dec = pr_m.get(k, (None, 0))
            dec = max(b_dec, p_dec, 1 if multi_seed else 0)
            cell = make_diff_cell(
                b_val,
                p_val,
                "lower",
                dec,
                is_added=is_added,
                is_removed=is_removed,
            )
            if cell.kind != "empty":
                rows.append(
                    TableRow(
                        cells=[
                            make_text_cell(k, is_added=is_added, is_removed=is_removed),
                            cell,
                        ],
                        is_added=is_added,
                        is_removed=is_removed,
                    )
                )
        if rows:
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=["Metric", "Diff"],
                        rows=rows,
                        title="Fitter Summary",
                        text_col_indices=(0,),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    raw_pr = pr_list[0][1] if len(pr_list) == 1 else None
    return render_section_output(
        blocks,
        "Fitter Summary",
        raw_pr,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


QUARTUS_FITTER_COL_MAP: Dict[str, Tuple[str, str, int]] = {
    "ALMs needed [=A-B+C]": ("ALMs Needed", "lower", 1),
    "[A] ALMs used in final placement": ("[A] ALMs Used", "lower", 1),
    "[B] Estimate of ALMs recoverable by dense packing": ("[B] ALMs Recoverable", "higher", 1),
    "[C] Estimate of ALMs unavailable": ("[C] ALMs Unavailable", "lower", 1),
    "ALMs used for memory": ("ALMs (Mem)", "lower", 1),
    "Combinational ALUTs": ("Comb ALUTs", "lower", 0),
    "Dedicated Logic Registers": ("Registers", "lower", 0),
    "I/O Registers": ("I/O Regs", "lower", 0),
    "Block Memory Bits": ("Block Mem Bits", "lower", 0),
    "M10Ks": ("M10Ks", "lower", 0),
    "DSP Blocks": ("DSPs", "lower", 0),
    "Pins": ("Pins", "lower", 0),
    "Virtual Pins": ("Virtual Pins", "lower", 0),
}

QUARTUS_NON_NUMERIC_COLS = {
    "Compilation Hierarchy Node",
    "Full Hierarchy Name",
    "Entity Name",
    "Library Name",
}


def parse_quartus_cell_value(raw: str) -> Tuple[Optional[float], Optional[float], int]:
    """Parse '1525.5 (0.5)' or '1779 (1)' or '32768' -> (cumulative, local, decimals)."""
    s = raw.strip()
    m = re.match(
        r"^([+-]?[\d,]+(?:\.(\d+))?)(?:\s*\(\s*([+-]?[\d,]+(?:\.\d+)?)\s*\))?$",
        s,
    )
    if not m:
        return None, None, 0
    cum = float(m.group(1).replace(",", ""))
    dec = len(m.group(2)) if m.group(2) else 0
    loc = float(m.group(3).replace(",", "")) if m.group(3) is not None else None
    return cum, loc, dec


def parse_fitter_utilization_csv(
    path: str,
) -> Tuple[List[ColSpec], "OrderedDict[str, Dict[str, Tuple[float, Optional[float]]]]"]:
    rows: "OrderedDict[str, Dict[str, Tuple[float, Optional[float]]]]" = OrderedDict()
    col_specs: List[ColSpec] = []
    inferred_dec: Dict[str, int] = {}

    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        numeric_cols = [c for c in fieldnames if c and c not in QUARTUS_NON_NUMERIC_COLS]

        for r in reader:
            full_name = (r.get("Full Hierarchy Name") or "").strip()
            node_name = (r.get("Compilation Hierarchy Node") or "").strip()
            key = full_name or node_name
            if not key:
                continue
            vals: Dict[str, Tuple[float, Optional[float]]] = {}
            for col in numeric_cols:
                cum, loc, dec = parse_quartus_cell_value(r.get(col, ""))
                if cum is not None:
                    vals[col] = (cum, loc)
                    inferred_dec[col] = max(inferred_dec.get(col, 0), dec)
            rows[key] = vals

    for col in numeric_cols:
        if col in QUARTUS_FITTER_COL_MAP:
            header, direction, dec = QUARTUS_FITTER_COL_MAP[col]
        else:
            header, direction, dec = col, "lower", inferred_dec.get(col, 0)
        col_specs.append(ColSpec(key=col, header=header, direction=direction, decimals=dec))

    return col_specs, rows


def format_quartus_hierarchy(full_name: str) -> str:
    parts = [p for p in full_name.strip().split("|") if p]
    return " / ".join(parts) if parts else full_name


def average_fitter_utilization(
    seed_paths: List[Tuple[str, str]],
) -> Tuple[List[ColSpec], "OrderedDict[str, Dict[str, Tuple[float, Optional[float]]]]"]:
    parsed = [parse_fitter_utilization_csv(p) for _, p in seed_paths]
    n = len(parsed)
    spec_map: "OrderedDict[str, ColSpec]" = OrderedDict()
    for specs, _ in parsed:
        for s in specs:
            spec_map.setdefault(s.key, s)
    col_specs = list(spec_map.values())

    all_keys = list(OrderedDict.fromkeys(k for _, rows in parsed for k in rows.keys()))
    avg_rows: "OrderedDict[str, Dict[str, Tuple[float, Optional[float]]]]" = OrderedDict()
    for k in all_keys:
        vals: Dict[str, Tuple[float, Optional[float]]] = {}
        for spec in col_specs:
            cums = [
                rows[k][spec.key][0] if (k in rows and spec.key in rows[k]) else 0.0
                for _, rows in parsed
            ]
            has_loc = any(
                k in rows and spec.key in rows[k] and rows[k][spec.key][1] is not None
                for _, rows in parsed
            )
            if has_loc:
                locs = [
                    rows[k][spec.key][1]
                    if (k in rows and spec.key in rows[k] and rows[k][spec.key][1] is not None)
                    else 0.0
                    for _, rows in parsed
                ]
                avg_loc: Optional[float] = sum(locs) / n
            else:
                avg_loc = None
            vals[spec.key] = (sum(cums) / n, avg_loc)
        avg_rows[k] = vals
    return col_specs, avg_rows


def _format_fitter_utilization_multi_report(
    col_specs: List[ColSpec],
    avg_rows: "OrderedDict[str, Dict[str, Tuple[float, Optional[float]]]]",
    seed_count: int,
) -> str:
    headers = ["Entity"] + [s.header for s in col_specs]
    rows: List[List[str]] = []
    for k, vals in avg_rows.items():
        row = [format_quartus_hierarchy(k)]
        for s in col_specs:
            cum, loc = vals.get(s.key, (0.0, None))
            dec = max(s.decimals, 1)
            if loc is not None:
                row.append(f"{format_num(cum, dec)} ({format_num(loc, dec)})")
            else:
                row.append(format_num(cum, dec))
        rows.append(row)
    return (
        f"PR Fitter Resource Utilization by Entity (averaged across {seed_count} seeds):\n\n"
        + format_fixed_table(headers, rows, left_cols=(0,))
    )


def diff_fitter_by_entity(
    base_csv: SeedPathsInput,
    pr_csv: SeedPathsInput,
    pr_pretty: Optional[str],
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "fitter_by_entity",
) -> str:
    base_list = _normalize_seed_paths(base_csv)
    pr_list = _normalize_seed_paths(pr_csv)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    multi_seed = len(base_list) > 1 or len(pr_list) > 1
    raw_path = (
        pr_pretty
        if (len(pr_list) == 1 and pr_pretty and os.path.isfile(pr_pretty))
        else (pr_list[0][1] if len(pr_list) == 1 else None)
    )
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_specs, pr_rows = average_fitter_utilization(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_fitter_utilization_multi_report(
                pr_specs, pr_rows, len(pr_list)
            )

    if has_pr and has_base:
        base_specs, base_rows = average_fitter_utilization(base_list)
        # Preserve PR column order, append any base-only columns
        spec_map = OrderedDict((s.key, s) for s in pr_specs)
        for s in base_specs:
            spec_map.setdefault(s.key, s)
        col_specs = [
            ColSpec(
                key=s.key,
                header=s.header,
                direction=s.direction,
                decimals=max(s.decimals, 1) if multi_seed else s.decimals,
            )
            for s in spec_map.values()
        ]

        all_keys = list(OrderedDict.fromkeys(list(pr_rows.keys()) + list(base_rows.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            in_base = k in base_rows
            in_pr = k in pr_rows
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            b_vals = base_rows.get(k, {})
            p_vals = pr_rows.get(k, {})

            cells: List[DiffCell] = []
            any_changed = False
            for spec in col_specs:
                b_pair = b_vals.get(spec.key, (0.0, None)) if in_base else (0.0, 0.0)
                p_pair = p_vals.get(spec.key, (0.0, None)) if in_pr else (0.0, 0.0)
                cell = make_diff_cell(
                    b_pair[0],
                    p_pair[0],
                    spec.direction,
                    spec.decimals,
                    is_added=is_added,
                    is_removed=is_removed,
                )
                if cell.kind == "empty" and b_pair[1] is not None and p_pair[1] is not None:
                    loc_cell = make_diff_cell(
                        b_pair[1],
                        p_pair[1],
                        spec.direction,
                        spec.decimals,
                        note="local",
                    )
                    if loc_cell.kind != "empty":
                        cell = loc_cell
                if cell.kind != "empty":
                    any_changed = True
                cells.append(cell)

            if not any_changed:
                continue

            label = format_quartus_hierarchy(k)
            rows.append(
                TableRow(
                    cells=[
                        make_text_cell(
                            label, is_code=True, is_added=is_added, is_removed=is_removed
                        )
                    ]
                    + cells,
                    is_added=is_added,
                    is_removed=is_removed,
                )
            )

        if rows:
            headers = ["Entity"] + [s.header for s in col_specs]
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=headers,
                        rows=rows,
                        title="Fitter Resource Utilization by Entity",
                        text_col_indices=(0,),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks,
        "Fitter Resource Utilization by Entity",
        raw_path,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


def parse_sta_summary(path: str) -> "OrderedDict[str, Dict[str, float]]":
    rows: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    current_type: Optional[str] = None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line.startswith("Type"):
                _, val = line.split(":", 1)
                current_type = val.strip()
                rows.setdefault(current_type, {})
            elif current_type and (line.startswith("Slack") or line.startswith("TNS")):
                key, val = line.split(":", 1)
                key = key.strip()
                m = re.match(r"^([+-]?[\d,]+(?:\.\d+)?)", val.strip())
                if m:
                    rows[current_type][key] = float(m.group(1).replace(",", ""))
    return rows


def average_sta_summary(
    seed_paths: List[Tuple[str, str]],
) -> Tuple[
    "OrderedDict[str, Dict[str, float]]",
    List[Tuple[str, "OrderedDict[str, Dict[str, float]]"]],
]:
    parsed: List[Tuple[str, "OrderedDict[str, Dict[str, float]]"]] = [
        (lbl, parse_sta_summary(p)) for lbl, p in seed_paths
    ]
    all_types = list(OrderedDict.fromkeys(t for _, r in parsed for t in r.keys()))
    avg: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    for t in all_types:
        entry: Dict[str, float] = {}
        for metric in ("Slack", "TNS"):
            vals = [r[t][metric] for _, r in parsed if t in r and metric in r[t]]
            if vals:
                entry[metric] = sum(vals) / len(vals)
        avg[t] = entry
    return avg, parsed


def _format_sta_summary_multi_report(
    avg_rows: "OrderedDict[str, Dict[str, float]]",
    parsed: List[Tuple[str, "OrderedDict[str, Dict[str, float]]"]],
) -> str:
    seed_labels = [lbl for lbl, _ in parsed]
    headers = ["Model / Analysis", "Metric", "Mean", "Min", "Max"] + seed_labels
    rows: List[List[str]] = []
    for t, metrics in avg_rows.items():
        for metric in ("Slack", "TNS"):
            if metric not in metrics:
                continue
            vals = [r[t][metric] for _, r in parsed if t in r and metric in r[t]]
            seed_cells = [
                format_num(r[t][metric], 3) if (t in r and metric in r[t]) else "n/a"
                for _, r in parsed
            ]
            rows.append(
                [
                    t,
                    f"{metric} (ns)",
                    format_num(metrics[metric], 3),
                    format_num(min(vals), 3),
                    format_num(max(vals), 3),
                ]
                + seed_cells
            )
    return (
        f"PR Timing Analysis Summary across {len(parsed)} seeds:\n\n"
        + format_fixed_table(headers, rows, left_cols=(0, 1))
    )


def diff_sta_summary(
    base_path: SeedPathsInput,
    pr_path: SeedPathsInput,
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "timing_summary",
) -> str:
    base_list = _normalize_seed_paths(base_path)
    pr_list = _normalize_seed_paths(pr_path)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_rows, pr_parsed = average_sta_summary(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_sta_summary_multi_report(pr_rows, pr_parsed)

    if has_pr and has_base:
        base_rows, _ = average_sta_summary(base_list)
        specs = [
            ColSpec("Slack", "Slack (ns)", "higher", 3),
            ColSpec("TNS", "TNS (ns)", "higher", 3),
        ]
        tbl = diff_table_rows(
            base_rows,
            pr_rows,
            specs,
            key_header="Model / Analysis",
            title="Timing Analysis Summary",
        )
        if tbl:
            tables.append((f"{svg_stem}.svg", tbl))

    blocks = render_tables_to_blocks(tables, svg_dir)
    raw_pr = pr_list[0][1] if len(pr_list) == 1 else None
    return render_section_output(
        blocks,
        "Timing Analysis Summary",
        raw_pr,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


UTILIZATION_COL_SPECS = [
    ColSpec("Total Cells", "Total Cells", "lower", 0),
    ColSpec("Total Area (um^2)", "Total Area (um^2)", "lower", 2),
    ColSpec("Combinational Cells", "Comb Cells", "lower", 0),
    ColSpec("Combinational Area (um^2)", "Comb Area (um^2)", "lower", 2),
    ColSpec("Sequential Cells", "Seq Cells", "lower", 0),
    ColSpec("Sequential Area (um^2)", "Seq Area (um^2)", "lower", 2),
]


def parse_utilization_csv(path: str) -> "OrderedDict[str, Dict[str, float]]":
    rows: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            node = (r.get("Hierarchy Node") or "").strip()
            if not node:
                continue
            vals: Dict[str, float] = {}
            for spec in UTILIZATION_COL_SPECS:
                raw = (r.get(spec.key) or "").strip().replace(",", "")
                if raw:
                    vals[spec.key] = float(raw)
            rows[node] = vals
    return rows


def diff_utilization_csv(
    base_csv: Optional[str],
    pr_csv: Optional[str],
    pr_pretty: Optional[str],
    *,
    title: str,
    key_header: str,
    svg_dir: Optional[str] = None,
    svg_stem: str = "utilization",
) -> str:
    has_pr = bool(pr_csv and os.path.isfile(pr_csv))
    has_base = bool(base_csv and os.path.isfile(base_csv))
    raw_path = pr_pretty if (pr_pretty and os.path.isfile(pr_pretty)) else pr_csv
    tables: List[Tuple[str, TableData]] = []

    if has_pr and has_base:
        base_rows = parse_utilization_csv(base_csv)
        pr_rows = parse_utilization_csv(pr_csv)
        tbl = diff_table_rows(
            base_rows,
            pr_rows,
            UTILIZATION_COL_SPECS,
            key_header=key_header,
            title=title,
            code_labels=True,
        )
        if tbl:
            tables.append((f"{svg_stem}.svg", tbl))

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks, title, raw_path, has_baseline=has_base, has_pr=has_pr
    )


def parse_gate_breakdown(
    path: str,
) -> Tuple["OrderedDict[str, Dict[str, float]]", "OrderedDict[str, Dict[str, float]]"]:
    """Parse Yosys or OpenROAD gate_breakdown.txt into (gates_table, inserted_table)."""
    gates: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    inserted: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    in_inserted = False

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or set(s) <= {"=", "-"}:
                continue
            if s.startswith("Inserted by OpenROAD"):
                in_inserted = True
                continue
            if "|" not in s:
                continue
            parts = [p.strip() for p in s.split("|")]
            if not in_inserted and len(parts) == 4:
                cell_type, cnt_s, area_s, pct_s = parts
                if cell_type == "Cell Type":
                    continue
                try:
                    cnt = float(cnt_s.replace(",", ""))
                    area = float(area_s.replace(",", ""))
                    pct = float(pct_s.rstrip("%").replace(",", ""))
                except ValueError:
                    continue
                gates[cell_type] = {"Count": cnt, "Area": area, "Pct": pct}
            elif in_inserted and len(parts) == 3:
                cat, cnt_s, area_s = parts
                if cat == "Inserted by OpenROAD":
                    continue
                try:
                    cnt = float(cnt_s.replace(",", ""))
                    area = float(area_s.replace(",", ""))
                except ValueError:
                    continue
                inserted[cat] = {"Count": cnt, "Area": area}

    return gates, inserted


def diff_gate_breakdown(
    base_path: Optional[str],
    pr_path: Optional[str],
    *,
    title: str,
    svg_dir: Optional[str] = None,
    svg_stem: str = "gate_breakdown",
) -> str:
    has_pr = bool(pr_path and os.path.isfile(pr_path))
    has_base = bool(base_path and os.path.isfile(base_path))
    tables: List[Tuple[str, TableData]] = []

    if has_pr and has_base:
        base_gates, base_ins = parse_gate_breakdown(base_path)
        pr_gates, pr_ins = parse_gate_breakdown(pr_path)

        gate_specs = [
            ColSpec("Count", "Count", "lower", 0),
            ColSpec("Area", "Total Area (um^2)", "lower", 2),
            ColSpec("Pct", "% Area", "neutral", 2),
        ]

        pin_totals = tuple(
            k for k in ("TOTAL", "TOTAL (logic)") if k in base_gates or k in pr_gates
        )
        gate_tbl = diff_table_rows(
            base_gates,
            pr_gates,
            gate_specs,
            key_header="Cell Type",
            title=title,
            code_labels=True,
            pin_last_keys=pin_totals,
        )
        if gate_tbl:
            tables.append((f"{svg_stem}.svg", gate_tbl))

        if base_ins or pr_ins:
            ins_specs = [
                ColSpec("Count", "Count", "lower", 0),
                ColSpec("Area", "Area (um^2)", "lower", 2),
            ]

            def ins_dir(row_key: str, spec: ColSpec) -> str:
                if row_key.lower() == "filler cells":
                    return "neutral"
                return spec.direction

            ins_tbl = diff_table_rows(
                base_ins,
                pr_ins,
                ins_specs,
                key_header="Inserted by OpenROAD",
                title=f"{title} (Inserted by OpenROAD)",
                row_direction_override=ins_dir,
            )
            if ins_tbl:
                tables.append((f"{svg_stem}_inserted.svg", ins_tbl))

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks, title, pr_path, has_baseline=has_base, has_pr=has_pr
    )


PNR_TIMING_DIRECTIONS: Dict[str, str] = {
    "Parasitics": "neutral",
    "Clock period (clk)": "neutral",
    "Setup WNS": "higher",
    "Setup TNS": "higher",
    "Setup violating endpoints": "lower",
    "Hold WNS": "higher",
    "Hold TNS": "higher",
    "Hold violating endpoints": "lower",
    "Min. period (period - setup WNS)": "lower",
    "Est. Fmax": "higher",
    "Clock skew (setup)": "abs_lower",
    "Max slew violations": "lower",
    "Max capacitance violations": "lower",
    "Max fanout violations": "lower",
    "Die area": "lower",
    "Core area": "lower",
    "Std cell area (logic + taps)": "lower",
    "Macro area": "lower",
    "Core utilization": "neutral",
    "Internal": "lower",
    "Switching": "lower",
    "Leakage": "lower",
    "Total": "lower",
    "SRAM power": "lower",
}


@dataclass
class TimingMetric:
    category: str
    name: str
    value: Optional[float]
    raw: str
    unit: str
    decimals: int


def parse_pnr_timing(path: str) -> "OrderedDict[Tuple[str, str], TimingMetric]":
    metrics: "OrderedDict[Tuple[str, str], TimingMetric]" = OrderedDict()
    category = "General"
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or set(s) <= {"=", "-"}:
                continue
            if s.startswith("-- "):
                sec = s[3:].rstrip("-").strip()
                sec = re.sub(r"\s*\(.*\)$", "", sec).strip()
                category = sec or "General"
                continue
            if ":" not in line or s.startswith("("):
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            m = re.match(r"^([+-]?[\d,]+(?:\.(\d+))?)(?:\s+(.*))?$", val)
            if m:
                num = float(m.group(1).replace(",", ""))
                dec = len(m.group(2)) if m.group(2) else 0
                unit = (m.group(3) or "").strip()
                metrics[(category, key)] = TimingMetric(category, key, num, val, unit, dec)
            else:
                metrics[(category, key)] = TimingMetric(category, key, None, val, "", 0)
    return metrics


def diff_pnr_timing(
    base_path: Optional[str],
    pr_path: Optional[str],
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "pnr_timing",
) -> str:
    has_pr = bool(pr_path and os.path.isfile(pr_path))
    has_base = bool(base_path and os.path.isfile(base_path))
    tables: List[Tuple[str, TableData]] = []

    if has_pr and has_base:
        base_m = parse_pnr_timing(base_path)
        pr_m = parse_pnr_timing(pr_path)
        all_keys = list(OrderedDict.fromkeys(list(pr_m.keys()) + list(base_m.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            cat, name = k
            in_base = k in base_m
            in_pr = k in pr_m
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            bm = base_m.get(k)
            pm = pr_m.get(k)
            unit = pm.unit if (pm and pm.unit) else (bm.unit if bm else "")
            label = f"{name} ({unit})" if unit else name
            direction = PNR_TIMING_DIRECTIONS.get(name, "lower")

            diff_cell = DiffCell(kind="empty")
            if (bm is not None and bm.value is not None) or (pm is not None and pm.value is not None):
                b_val = bm.value if bm is not None else None
                p_val = pm.value if pm is not None else None
                if b_val is None or p_val is None:
                    b_raw = bm.raw if bm else "n/a"
                    p_raw = pm.raw if pm else "n/a"
                    diff_cell = make_raw_status_cell(b_raw, p_raw, is_removed=is_removed)
                else:
                    dec = max(bm.decimals if bm else 0, pm.decimals if pm else 0)
                    diff_cell = make_diff_cell(
                        b_val,
                        p_val,
                        direction,
                        dec,
                        is_added=is_added,
                        is_removed=is_removed,
                    )
            else:
                b_raw = bm.raw if bm else "n/a"
                p_raw = pm.raw if pm else "n/a"
                diff_cell = make_raw_status_cell(b_raw, p_raw, is_removed=is_removed)

            if diff_cell.kind != "empty":
                rows.append(
                    TableRow(
                        cells=[
                            make_text_cell(cat, is_muted=True, is_removed=is_removed),
                            make_text_cell(label, is_added=is_added, is_removed=is_removed),
                            diff_cell,
                        ],
                        is_added=is_added,
                        is_removed=is_removed,
                    )
                )

        if rows:
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=["Category", "Metric", "Diff"],
                        rows=rows,
                        title="Post-PnR Timing Summary",
                        text_col_indices=(0, 1),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks, "Post-PnR Timing Summary", pr_path, has_baseline=has_base, has_pr=has_pr
    )


COREMARK_DIRECTIONS: Dict[str, str] = {
    "Iterations": "neutral",
    "Timed Cycles": "lower",
    "Instructions Retired": "lower",
    "CPI (Cycles / Instret)": "lower",
    "IPC (Instret / Cycle)": "higher",
    "CoreMark / MHz": "higher",
    "Stall Cycles (timed)": "lower",
    "Flush Cycles (timed)": "lower",
    "Total Sim Cycles": "lower",
    "Total Sim Instret": "lower",
}

COREMARK_SKIP_KEYS = {"ISA Config"}


def parse_coremark_metrics(path: str) -> "OrderedDict[str, Tuple[float, int]]":
    metrics: "OrderedDict[str, Tuple[float, int]]" = OrderedDict()
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not key or key in COREMARK_SKIP_KEYS:
                continue
            m = re.match(r"^([+-]?[\d,]+(?:\.(\d+))?)", val)
            if not m:
                continue
            num = float(m.group(1).replace(",", ""))
            dec = len(m.group(2)) if m.group(2) else 0
            metrics[key] = (num, dec)
    return metrics


def diff_coremark_metrics(
    base_path: Optional[str],
    pr_path: Optional[str],
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "coremark",
) -> str:
    has_pr = bool(pr_path and os.path.isfile(pr_path))
    has_base = bool(base_path and os.path.isfile(base_path))
    tables: List[Tuple[str, TableData]] = []

    if has_pr and has_base:
        base_m = parse_coremark_metrics(base_path)
        pr_m = parse_coremark_metrics(pr_path)
        all_keys = list(OrderedDict.fromkeys(list(pr_m.keys()) + list(base_m.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            in_base = k in base_m
            in_pr = k in pr_m
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            b_val, b_dec = base_m.get(k, (None, 0))
            p_val, p_dec = pr_m.get(k, (None, 0))
            dec = max(b_dec, p_dec)
            direction = COREMARK_DIRECTIONS.get(k, "lower")
            cell = make_diff_cell(
                b_val,
                p_val,
                direction,
                dec,
                is_added=is_added,
                is_removed=is_removed,
            )
            if cell.kind != "empty":
                rows.append(
                    TableRow(
                        cells=[
                            make_text_cell(k, is_added=is_added, is_removed=is_removed),
                            cell,
                        ],
                        is_added=is_added,
                        is_removed=is_removed,
                    )
                )
        if rows:
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=["Metric", "Diff"],
                        rows=rows,
                        title="CoreMark Metrics",
                        text_col_indices=(0,),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks, "CoreMark Metrics", pr_path, has_baseline=has_base, has_pr=has_pr
    )


EMBENCH_COL_SPECS = [
    ColSpec("Text(B)", "Text (B)", "lower", 0),
    ColSpec("Cycles", "Cycles", "lower", 0),
    ColSpec("Instret", "Instret", "lower", 0),
    ColSpec("CPI", "CPI", "lower", 4),
    ColSpec("IPC", "IPC", "higher", 4),
    ColSpec("Stall%", "Stall (%)", "lower", 2),
    ColSpec("Flush%", "Flush (%)", "lower", 2),
]


def parse_embench_metrics(
    path: str,
) -> Tuple["OrderedDict[str, Optional[str]]", "OrderedDict[str, Dict[str, float]]"]:
    statuses: "OrderedDict[str, Optional[str]]" = OrderedDict()
    rows: "OrderedDict[str, Dict[str, float]]" = OrderedDict()

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if (
                not s
                or set(s) <= {"-", "="}
                or s.startswith("ISA Config:")
                or s.startswith("Benchmark ")
            ):
                continue
            toks = s.split()
            name = toks[0]
            try:
                if name == "GEOMEAN" and len(toks) >= 3:
                    statuses[name] = None
                    rows[name] = {
                        "CPI": float(toks[1]),
                        "IPC": float(toks[2]),
                    }
                elif name == "TOTAL/AGG" and len(toks) >= 8:
                    statuses[name] = toks[1]
                    rows[name] = {
                        "Cycles": float(toks[2]),
                        "Instret": float(toks[3]),
                        "CPI": float(toks[4]),
                        "IPC": float(toks[5]),
                        "Stall%": float(toks[6].rstrip("%")),
                        "Flush%": float(toks[7].rstrip("%")),
                    }
                elif len(toks) >= 9:
                    statuses[name] = toks[1]
                    rows[name] = {
                        "Text(B)": float(toks[2]),
                        "Cycles": float(toks[3]),
                        "Instret": float(toks[4]),
                        "CPI": float(toks[5]),
                        "IPC": float(toks[6]),
                        "Stall%": float(toks[7].rstrip("%")),
                        "Flush%": float(toks[8].rstrip("%")),
                    }
            except ValueError:
                continue

    return statuses, rows


def diff_embench_metrics(
    base_path: Optional[str],
    pr_path: Optional[str],
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "embench",
) -> str:
    has_pr = bool(pr_path and os.path.isfile(pr_path))
    has_base = bool(base_path and os.path.isfile(base_path))
    tables: List[Tuple[str, TableData]] = []

    if has_pr and has_base:
        base_status, base_rows = parse_embench_metrics(base_path)
        pr_status, pr_rows = parse_embench_metrics(pr_path)
        pin_last = ("TOTAL/AGG", "GEOMEAN")
        all_keys: List[str] = []
        seen = set()
        for src in (pr_rows, base_rows):
            for k in src:
                if k not in seen and k not in pin_last:
                    seen.add(k)
                    all_keys.append(k)
        for k in pin_last:
            if k in pr_rows or k in base_rows:
                all_keys.append(k)

        rows: List[TableRow] = []
        for k in all_keys:
            in_base = k in base_rows
            in_pr = k in pr_rows
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            is_total = k in pin_last
            b_vals = base_rows.get(k, {})
            p_vals = pr_rows.get(k, {})

            status_cell = make_status_cell(
                base_status.get(k) if in_base else None,
                pr_status.get(k) if in_pr else None,
                is_removed=is_removed,
            )
            cells: List[DiffCell] = [status_cell]
            any_changed = status_cell.kind != "empty"
            for spec in EMBENCH_COL_SPECS:
                b_v = b_vals.get(spec.key) if in_base else (0.0 if spec.key in p_vals else None)
                p_v = p_vals.get(spec.key) if in_pr else (0.0 if spec.key in b_vals else None)
                cell = make_diff_cell(
                    b_v,
                    p_v,
                    spec.direction,
                    spec.decimals,
                    is_added=is_added,
                    is_removed=is_removed,
                )
                if cell.kind != "empty":
                    any_changed = True
                cells.append(cell)

            if not any_changed:
                continue

            label_cell = make_text_cell(
                k,
                is_code=not is_total,
                is_bold=is_total,
                is_added=is_added,
                is_removed=is_removed,
            )
            rows.append(
                TableRow(
                    cells=[label_cell] + cells,
                    is_added=is_added,
                    is_removed=is_removed,
                    is_total=is_total,
                )
            )

        if rows:
            headers = ["Benchmark", "Status"] + [s.header for s in EMBENCH_COL_SPECS]
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=headers,
                        rows=rows,
                        title="Embench-IoT Metrics",
                        text_col_indices=(0,),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks, "Embench-IoT Metrics", pr_path, has_baseline=has_base, has_pr=has_pr
    )


ECP5_UTIL_COL_SPECS = [
    ColSpec("LUT4 (TRELLIS_COMB)", "LUT4", "lower", 0),
    ColSpec("FF (TRELLIS_FF)", "FF", "lower", 0),
    ColSpec("BRAM (DP16KD)", "BRAM", "lower", 0),
    ColSpec("DSP (MULT18X18D)", "DSP", "lower", 0),
    ColSpec("IO (TRELLIS_IO)", "IO", "lower", 0),
    ColSpec("Total Cells", "Total Cells", "lower", 0),
]

ECP5_SUMMARY_SKIP_KEYS = {"Device"}


def parse_ecp5_pnr_summary(path: str) -> "OrderedDict[Tuple[str, str], Tuple[float, int]]":
    metrics: "OrderedDict[Tuple[str, str], Tuple[float, int]]" = OrderedDict()
    category = "Device Resource Utilization"
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or set(s) <= {"=", "-"}:
                continue
            if s.startswith("-- "):
                sec = s[3:].rstrip("-").strip()
                sec = re.sub(r"\s*\(.*\)$", "", sec).strip()
                category = sec or category
                continue
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not key or key in ECP5_SUMMARY_SKIP_KEYS:
                continue
            m = re.match(r"^([+-]?[\d,]+(?:\.(\d+))?)", val)
            if not m:
                continue
            num = float(m.group(1).replace(",", ""))
            dec = len(m.group(2)) if m.group(2) else 0
            metrics[(category, key)] = (num, dec)
    return metrics


def average_ecp5_pnr_summary(
    seed_paths: List[Tuple[str, str]],
) -> Tuple[
    "OrderedDict[Tuple[str, str], Tuple[float, int]]",
    List[Tuple[str, "OrderedDict[Tuple[str, str], Tuple[float, int]]"]],
]:
    parsed: List[Tuple[str, "OrderedDict[Tuple[str, str], Tuple[float, int]]"]] = [
        (lbl, parse_ecp5_pnr_summary(p)) for lbl, p in seed_paths
    ]
    n = len(parsed)
    all_keys = list(OrderedDict.fromkeys(k for _, m in parsed for k in m.keys()))
    avg: "OrderedDict[Tuple[str, str], Tuple[float, int]]" = OrderedDict()
    for k in all_keys:
        vals = [m[k][0] if k in m else 0.0 for _, m in parsed]
        dec = max((m[k][1] for _, m in parsed if k in m), default=0)
        avg[k] = (sum(vals) / n, dec)
    return avg, parsed


def _format_ecp5_pnr_summary_multi_report(
    avg_m: "OrderedDict[Tuple[str, str], Tuple[float, int]]",
    parsed: List[Tuple[str, "OrderedDict[Tuple[str, str], Tuple[float, int]]"]],
) -> str:
    seed_labels = [lbl for lbl, _ in parsed]
    headers = ["Category", "Metric", "Mean", "Min", "Max"] + seed_labels
    rows: List[List[str]] = []
    for (cat, name), (mean_val, base_dec) in avg_m.items():
        mean_dec = max(base_dec, 1)
        seed_vals = [m[(cat, name)][0] if (cat, name) in m else 0.0 for _, m in parsed]
        rows.append(
            [
                cat,
                name,
                format_num(mean_val, mean_dec),
                format_num(min(seed_vals), base_dec),
                format_num(max(seed_vals), base_dec),
            ]
            + [format_num(v, base_dec) for v in seed_vals]
        )
    return (
        f"PR ECP5 PnR Summary across {len(parsed)} seeds:\n\n"
        + format_fixed_table(headers, rows, left_cols=(0, 1))
    )


def diff_ecp5_pnr_summary(
    base_path: SeedPathsInput,
    pr_path: SeedPathsInput,
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "pnr_summary",
) -> str:
    base_list = _normalize_seed_paths(base_path)
    pr_list = _normalize_seed_paths(pr_path)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    multi_seed = len(base_list) > 1 or len(pr_list) > 1
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_m, pr_parsed = average_ecp5_pnr_summary(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_ecp5_pnr_summary_multi_report(pr_m, pr_parsed)

    if has_pr and has_base:
        base_m, _ = average_ecp5_pnr_summary(base_list)
        all_keys = list(OrderedDict.fromkeys(list(pr_m.keys()) + list(base_m.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            cat, name = k
            in_base = k in base_m
            in_pr = k in pr_m
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            b_val, b_dec = base_m.get(k, (None, 0))
            p_val, p_dec = pr_m.get(k, (None, 0))
            dec = max(b_dec, p_dec, 1 if multi_seed else 0)
            cell = make_diff_cell(
                b_val,
                p_val,
                "lower",
                dec,
                is_added=is_added,
                is_removed=is_removed,
            )
            if cell.kind != "empty":
                rows.append(
                    TableRow(
                        cells=[
                            make_text_cell(cat, is_muted=True, is_removed=is_removed),
                            make_text_cell(name, is_added=is_added, is_removed=is_removed),
                            cell,
                        ],
                        is_added=is_added,
                        is_removed=is_removed,
                    )
                )
        if rows:
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=["Category", "Metric", "Diff"],
                        rows=rows,
                        title="ECP5 PnR Summary",
                        text_col_indices=(0, 1),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    raw_pr = pr_list[0][1] if len(pr_list) == 1 else None
    return render_section_output(
        blocks,
        "ECP5 PnR Summary",
        raw_pr,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


def parse_ecp5_utilization_csv(path: str) -> "OrderedDict[str, Dict[str, float]]":
    rows: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            node = (r.get("Hierarchy Node") or "").strip()
            if not node:
                continue
            vals: Dict[str, float] = {}
            for spec in ECP5_UTIL_COL_SPECS:
                raw = (r.get(spec.key) or "").strip().replace(",", "")
                if raw:
                    vals[spec.key] = float(raw)
            rows[node] = vals
    return rows


def average_ecp5_utilization(
    seed_paths: List[Tuple[str, str]],
) -> "OrderedDict[str, Dict[str, float]]":
    parsed = [parse_ecp5_utilization_csv(p) for _, p in seed_paths]
    n = len(parsed)
    all_nodes = list(OrderedDict.fromkeys(node for r in parsed for node in r.keys()))
    avg_rows: "OrderedDict[str, Dict[str, float]]" = OrderedDict()
    for node in all_nodes:
        vals: Dict[str, float] = {}
        for spec in ECP5_UTIL_COL_SPECS:
            cvals = [r[node].get(spec.key, 0.0) if node in r else 0.0 for r in parsed]
            vals[spec.key] = sum(cvals) / n
        avg_rows[node] = vals
    return avg_rows


def _format_ecp5_utilization_multi_report(
    avg_rows: "OrderedDict[str, Dict[str, float]]",
    seed_count: int,
) -> str:
    headers = ["Hierarchy / Instance"] + [s.header for s in ECP5_UTIL_COL_SPECS]
    rows: List[List[str]] = []
    for node, vals in avg_rows.items():
        row = [node] + [
            format_num(vals.get(s.key, 0.0), max(s.decimals, 1))
            for s in ECP5_UTIL_COL_SPECS
        ]
        rows.append(row)
    return (
        f"PR ECP5 Utilization by Entity (averaged across {seed_count} seeds):\n\n"
        + format_fixed_table(headers, rows, left_cols=(0,))
    )


def diff_ecp5_by_entity(
    base_csv: SeedPathsInput,
    pr_csv: SeedPathsInput,
    pr_pretty: Optional[str],
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "pnr_by_entity",
) -> str:
    base_list = _normalize_seed_paths(base_csv)
    pr_list = _normalize_seed_paths(pr_csv)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    multi_seed = len(base_list) > 1 or len(pr_list) > 1
    raw_path = (
        pr_pretty
        if (len(pr_list) == 1 and pr_pretty and os.path.isfile(pr_pretty))
        else (pr_list[0][1] if len(pr_list) == 1 else None)
    )
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_rows = average_ecp5_utilization(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_ecp5_utilization_multi_report(pr_rows, len(pr_list))

    if has_pr and has_base:
        base_rows = average_ecp5_utilization(base_list)
        col_specs = [
            ColSpec(
                key=s.key,
                header=s.header,
                direction=s.direction,
                decimals=max(s.decimals, 1) if multi_seed else s.decimals,
            )
            for s in ECP5_UTIL_COL_SPECS
        ]
        tbl = diff_table_rows(
            base_rows,
            pr_rows,
            col_specs,
            key_header="Hierarchy / Instance",
            title="ECP5 Utilization by Entity",
            code_labels=True,
        )
        if tbl:
            tables.append((f"{svg_stem}.svg", tbl))

    blocks = render_tables_to_blocks(tables, svg_dir)
    return render_section_output(
        blocks,
        "ECP5 Utilization by Entity",
        raw_path,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


ECP5_TIMING_DIRECTIONS: Dict[str, str] = {
    "Target frequency": "neutral",
    "Achieved Fmax": "higher",
    "Setup slack": "higher",
    "Logic delay": "lower",
    "Routing delay": "lower",
    "Total path delay": "lower",
}

ECP5_TIMING_SKIP_KEYS = {"Clock", "From", "To"}


def parse_ecp5_timing(path: str) -> "OrderedDict[Tuple[str, str], TimingMetric]":
    metrics: "OrderedDict[Tuple[str, str], TimingMetric]" = OrderedDict()
    category = "Timing"
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            s = line.strip()
            if not s or set(s) <= {"=", "-"}:
                continue
            if s.startswith("-- "):
                sec = s[3:].rstrip("-").strip()
                category = sec or category
                continue
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip()
            val = val.strip()
            if not key or key in ECP5_TIMING_SKIP_KEYS:
                continue
            m = re.match(r"^([+-]?[\d,]+(?:\.(\d+))?)(?:\s+([A-Za-z0-9^/%]+))?", val)
            if m:
                num = float(m.group(1).replace(",", ""))
                dec = len(m.group(2)) if m.group(2) else 0
                unit = (m.group(3) or "").strip()
                metrics[(category, key)] = TimingMetric(category, key, num, val, unit, dec)
            else:
                metrics[(category, key)] = TimingMetric(category, key, None, val, "", 0)
    return metrics


def average_ecp5_timing(
    seed_paths: List[Tuple[str, str]],
) -> Tuple[
    "OrderedDict[Tuple[str, str], TimingMetric]",
    List[Tuple[str, "OrderedDict[Tuple[str, str], TimingMetric]"]],
]:
    parsed: List[Tuple[str, "OrderedDict[Tuple[str, str], TimingMetric]"]] = [
        (lbl, parse_ecp5_timing(p)) for lbl, p in seed_paths
    ]
    all_keys = list(OrderedDict.fromkeys(k for _, m in parsed for k in m.keys()))
    avg: "OrderedDict[Tuple[str, str], TimingMetric]" = OrderedDict()
    for k in all_keys:
        cat, name = k
        entries = [m[k] for _, m in parsed if k in m]
        num_entries = [e for e in entries if e.value is not None]
        if num_entries:
            mean_val = sum(e.value for e in num_entries if e.value is not None) / len(num_entries)
            dec = max(e.decimals for e in num_entries)
            unit = next((e.unit for e in num_entries if e.unit), "")
            raw = f"{format_num(mean_val, dec)} {unit}".strip()
            avg[k] = TimingMetric(cat, name, mean_val, raw, unit, dec)
        elif name == "Timing status":
            total = len(entries)
            pass_count = sum(1 for e in entries if e.raw.upper() == "PASS")
            if total == 1:
                agg_raw = entries[0].raw
            elif pass_count == total:
                agg_raw = "PASS"
            else:
                agg_raw = f"{pass_count}/{total}"
            avg[k] = TimingMetric(cat, name, None, agg_raw, "", 0)
        else:
            unique_vals = list(OrderedDict.fromkeys(e.raw for e in entries))
            agg_raw = unique_vals[0] if len(unique_vals) == 1 else ", ".join(unique_vals)
            avg[k] = TimingMetric(cat, name, None, agg_raw, "", 0)
    return avg, parsed


def _format_ecp5_timing_multi_report(
    avg_m: "OrderedDict[Tuple[str, str], TimingMetric]",
    parsed: List[Tuple[str, "OrderedDict[Tuple[str, str], TimingMetric]"]],
) -> str:
    seed_labels = [lbl for lbl, _ in parsed]
    headers = ["Category", "Metric", "Mean", "Min", "Max"] + seed_labels
    rows: List[List[str]] = []
    for k, tm in avg_m.items():
        cat, name = k
        label = f"{name} ({tm.unit})" if tm.unit else name
        if tm.value is not None:
            dec = max(tm.decimals, 1)
            vals = [m[k].value for _, m in parsed if k in m and m[k].value is not None]
            seed_cells = [
                format_num(m[k].value, tm.decimals)
                if (k in m and m[k].value is not None)
                else "n/a"
                for _, m in parsed
            ]
            rows.append(
                [
                    cat,
                    label,
                    format_num(tm.value, dec),
                    format_num(min(vals), tm.decimals),
                    format_num(max(vals), tm.decimals),
                ]
                + seed_cells
            )
        else:
            seed_cells = [m[k].raw if k in m else "n/a" for _, m in parsed]
            rows.append([cat, label, tm.raw, "-", "-"] + seed_cells)
    return (
        f"PR ECP5 Timing Summary across {len(parsed)} seeds:\n\n"
        + format_fixed_table(headers, rows, left_cols=(0, 1))
    )


def diff_ecp5_timing(
    base_path: SeedPathsInput,
    pr_path: SeedPathsInput,
    *,
    svg_dir: Optional[str] = None,
    svg_stem: str = "timing_summary",
) -> str:
    base_list = _normalize_seed_paths(base_path)
    pr_list = _normalize_seed_paths(pr_path)
    has_pr = bool(pr_list)
    has_base = bool(base_list)
    multi_seed = len(base_list) > 1 or len(pr_list) > 1
    tables: List[Tuple[str, TableData]] = []
    full_report_text: Optional[str] = None

    if has_pr:
        pr_m, pr_parsed = average_ecp5_timing(pr_list)
        if len(pr_list) > 1:
            full_report_text = _format_ecp5_timing_multi_report(pr_m, pr_parsed)

    if has_pr and has_base:
        base_m, _ = average_ecp5_timing(base_list)
        all_keys = list(OrderedDict.fromkeys(list(pr_m.keys()) + list(base_m.keys())))
        rows: List[TableRow] = []
        for k in all_keys:
            cat, name = k
            in_base = k in base_m
            in_pr = k in pr_m
            is_added = not in_base and in_pr
            is_removed = in_base and not in_pr
            bm = base_m.get(k)
            pm = pr_m.get(k)
            unit = pm.unit if (pm and pm.unit) else (bm.unit if bm else "")
            label = f"{name} ({unit})" if unit else name
            direction = ECP5_TIMING_DIRECTIONS.get(name, "lower")

            diff_cell = DiffCell(kind="empty")
            if (bm is not None and bm.value is not None) and (pm is not None and pm.value is not None):
                dec = max(bm.decimals, pm.decimals, 1 if multi_seed else 0)
                diff_cell = make_diff_cell(
                    bm.value,
                    pm.value,
                    direction,
                    dec,
                    is_added=is_added,
                    is_removed=is_removed,
                )
            else:
                b_raw = bm.raw if bm else "n/a"
                p_raw = pm.raw if pm else "n/a"
                if b_raw != p_raw:
                    if name == "Timing status":
                        diff_cell = make_status_cell(b_raw, p_raw, is_removed=is_removed)
                    else:
                        diff_cell = make_raw_status_cell(b_raw, p_raw, is_removed=is_removed)

            if diff_cell.kind != "empty":
                rows.append(
                    TableRow(
                        cells=[
                            make_text_cell(cat, is_muted=True, is_removed=is_removed),
                            make_text_cell(label, is_added=is_added, is_removed=is_removed),
                            diff_cell,
                        ],
                        is_added=is_added,
                        is_removed=is_removed,
                    )
                )

        if rows:
            tables.append(
                (
                    f"{svg_stem}.svg",
                    TableData(
                        headers=["Category", "Metric", "Diff"],
                        rows=rows,
                        title="ECP5 Timing Summary",
                        text_col_indices=(0, 1),
                    ),
                )
            )

    blocks = render_tables_to_blocks(tables, svg_dir)
    raw_pr = pr_list[0][1] if len(pr_list) == 1 else None
    return render_section_output(
        blocks,
        "ECP5 Timing Summary",
        raw_pr,
        has_baseline=has_base,
        has_pr=has_pr,
        seed_note=format_seed_note(len(base_list), len(pr_list)),
        full_report_text=full_report_text,
    )


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def write_file(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def cmd_de1_soc(args: argparse.Namespace) -> None:
    os.makedirs(args.out_dir, exist_ok=True)

    fit_md = diff_fit_summary(
        resolve_report_paths(args.base_dir, "output_files/utoss-risc-v.fit.summary"),
        resolve_report_paths(args.pr_dir, "output_files/utoss-risc-v.fit.summary"),
        svg_dir=args.out_dir,
        svg_stem="fitter_summary",
    )
    write_file(os.path.join(args.out_dir, "fitter_summary.md"), fit_md)

    pr_pretty_paths = resolve_report_paths(args.pr_dir, "metrics/fitter_utilization.pretty.txt")
    entity_md = diff_fitter_by_entity(
        resolve_report_paths(args.base_dir, "metrics/fitter_utilization.csv"),
        resolve_report_paths(args.pr_dir, "metrics/fitter_utilization.csv"),
        pr_pretty_paths[0][1] if len(pr_pretty_paths) == 1 else None,
        svg_dir=args.out_dir,
        svg_stem="fitter_by_entity",
    )
    write_file(os.path.join(args.out_dir, "fitter_by_entity.md"), entity_md)

    sta_md = diff_sta_summary(
        resolve_report_paths(args.base_dir, "output_files/utoss-risc-v.sta.summary"),
        resolve_report_paths(args.pr_dir, "output_files/utoss-risc-v.sta.summary"),
        svg_dir=args.out_dir,
        svg_stem="timing_summary",
    )
    write_file(os.path.join(args.out_dir, "timing_summary.md"), sta_md)


def cmd_ecp5(args: argparse.Namespace) -> None:
    os.makedirs(args.out_dir, exist_ok=True)

    summary_md = diff_ecp5_pnr_summary(
        resolve_report_paths(args.base_dir, "pnr_summary.txt"),
        resolve_report_paths(args.pr_dir, "pnr_summary.txt"),
        svg_dir=args.out_dir,
        svg_stem="pnr_summary",
    )
    write_file(os.path.join(args.out_dir, "pnr_summary.md"), summary_md)

    pr_pretty_paths = resolve_report_paths(args.pr_dir, "pnr_utilization.pretty.txt")
    entity_md = diff_ecp5_by_entity(
        resolve_report_paths(args.base_dir, "pnr_utilization.csv"),
        resolve_report_paths(args.pr_dir, "pnr_utilization.csv"),
        pr_pretty_paths[0][1] if len(pr_pretty_paths) == 1 else None,
        svg_dir=args.out_dir,
        svg_stem="pnr_by_entity",
    )
    write_file(os.path.join(args.out_dir, "pnr_by_entity.md"), entity_md)

    timing_md = diff_ecp5_timing(
        resolve_report_paths(args.base_dir, "timing_summary.txt"),
        resolve_report_paths(args.pr_dir, "timing_summary.txt"),
        svg_dir=args.out_dir,
        svg_stem="timing_summary",
    )
    write_file(os.path.join(args.out_dir, "timing_summary.md"), timing_md)


def cmd_hardening(args: argparse.Namespace) -> None:
    os.makedirs(args.out_dir, exist_ok=True)

    synth_util_md = diff_utilization_csv(
        os.path.join(args.base_dir, "metrics/synthesis_utilization.csv") if args.base_dir else None,
        os.path.join(args.pr_dir, "metrics/synthesis_utilization.csv"),
        os.path.join(args.pr_dir, "metrics/synthesis_utilization.pretty.txt"),
        title="Hardening Utilization by Entity",
        key_header="Hierarchy / Module",
        svg_dir=args.out_dir,
        svg_stem="hardening_utilization",
    )
    write_file(os.path.join(args.out_dir, "hardening_utilization.md"), synth_util_md)

    synth_gates_md = diff_gate_breakdown(
        os.path.join(args.base_dir, "metrics/gate_breakdown.txt") if args.base_dir else None,
        os.path.join(args.pr_dir, "metrics/gate_breakdown.txt"),
        title="Hardening Gate Breakdown",
        svg_dir=args.out_dir,
        svg_stem="hardening_gate_breakdown",
    )
    write_file(os.path.join(args.out_dir, "hardening_gate_breakdown.md"), synth_gates_md)

    pnr_util_md = diff_utilization_csv(
        os.path.join(args.base_dir, "metrics/pnr_utilization.csv") if args.base_dir else None,
        os.path.join(args.pr_dir, "metrics/pnr_utilization.csv"),
        os.path.join(args.pr_dir, "metrics/pnr_utilization.pretty.txt"),
        title="Post-PnR Utilization by Hierarchy",
        key_header="Hierarchy / Instance",
        svg_dir=args.out_dir,
        svg_stem="pnr_utilization",
    )
    write_file(os.path.join(args.out_dir, "pnr_utilization.md"), pnr_util_md)

    pnr_gates_md = diff_gate_breakdown(
        os.path.join(args.base_dir, "metrics/pnr_gate_breakdown.txt") if args.base_dir else None,
        os.path.join(args.pr_dir, "metrics/pnr_gate_breakdown.txt"),
        title="Post-PnR Gate Breakdown",
        svg_dir=args.out_dir,
        svg_stem="pnr_gate_breakdown",
    )
    write_file(os.path.join(args.out_dir, "pnr_gate_breakdown.md"), pnr_gates_md)

    pnr_timing_md = diff_pnr_timing(
        os.path.join(args.base_dir, "metrics/pnr_timing.txt") if args.base_dir else None,
        os.path.join(args.pr_dir, "metrics/pnr_timing.txt"),
        svg_dir=args.out_dir,
        svg_stem="pnr_timing",
    )
    write_file(os.path.join(args.out_dir, "pnr_timing.md"), pnr_timing_md)


def cmd_benchmarks(args: argparse.Namespace) -> None:
    os.makedirs(args.out_dir, exist_ok=True)

    coremark_md = diff_coremark_metrics(
        os.path.join(args.base_dir, "coremark_metrics.txt") if args.base_dir else None,
        os.path.join(args.pr_dir, "coremark_metrics.txt"),
        svg_dir=args.out_dir,
        svg_stem="coremark",
    )
    write_file(os.path.join(args.out_dir, "coremark.md"), coremark_md)

    embench_md = diff_embench_metrics(
        os.path.join(args.base_dir, "embench_metrics.txt") if args.base_dir else None,
        os.path.join(args.pr_dir, "embench_metrics.txt"),
        svg_dir=args.out_dir,
        svg_stem="embench",
    )
    write_file(os.path.join(args.out_dir, "embench.md"), embench_md)


_SVG_ATTR_RE = re.compile(r'(<(?:img|source)\b[^>]*\b(?:src|srcset)=")([^"]+\.svg)(")')


def default_svg_dir_for_output(output_path: str) -> str:
    abs_out = os.path.abspath(output_path)
    out_dir = os.path.dirname(abs_out)
    stem, _ = os.path.splitext(os.path.basename(abs_out))
    return os.path.join(out_dir, f"{stem}-svgs")


def read_and_relocate_md(
    md_path: str,
    src_dir: str,
    svg_root_dir: str,
    svg_subdir: str,
    svg_link_prefix: str,
) -> str:
    """Read a per-report .md, copy referenced sibling SVGs, and rewrite img src paths."""
    if not os.path.isfile(md_path):
        return "*missing*"
    with open(md_path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read().strip()

    # Only rewrite SVG image links outside raw collapsible full-report blocks.
    marker = "<!-- FULL_REPORT_START -->"
    if marker in text:
        head, tail = text.split(marker, 1)
        tail = marker + tail
    else:
        head, tail = text, ""

    def _rewrite(match: re.Match) -> str:
        prefix, fname, suffix = match.group(1), match.group(2), match.group(3)
        base_fname = os.path.basename(fname)
        src_svg = os.path.join(src_dir, fname)
        if os.path.isfile(src_svg):
            dst_dir = os.path.join(svg_root_dir, svg_subdir)
            os.makedirs(dst_dir, exist_ok=True)
            shutil.copy2(src_svg, os.path.join(dst_dir, base_fname))
        new_rel = "/".join(p for p in (svg_link_prefix, svg_subdir, base_fname) if p)
        return f"{prefix}{new_rel}{suffix}"

    head = _SVG_ATTR_RE.sub(_rewrite, head)
    return head + tail


def cmd_aggregate(args: argparse.Namespace) -> None:
    artifacts_dir = args.artifacts_dir
    output_abs = os.path.abspath(args.output)
    svg_dir = os.path.abspath(args.svg_dir) if args.svg_dir else default_svg_dir_for_output(output_abs)

    # Start from a clean sibling SVG directory so stale tables never linger.
    if os.path.isdir(svg_dir):
        shutil.rmtree(svg_dir)
    os.makedirs(svg_dir, exist_ok=True)

    if args.image_base_url:
        svg_link_prefix = args.image_base_url.rstrip("/")
    else:
        rel_svg = os.path.relpath(svg_dir, os.path.dirname(output_abs))
        svg_link_prefix = rel_svg.replace(os.sep, "/")

    # Emit compact legend SVG pair (light + dark)
    legend_light_xml, legend_w, legend_h = svg_table.render_legend_svg(theme="light")
    legend_dark_xml, _, _ = svg_table.render_legend_svg(theme="dark")
    write_file(os.path.join(svg_dir, "legend-light.svg"), legend_light_xml)
    write_file(os.path.join(svg_dir, "legend-dark.svg"), legend_dark_xml)
    legend_light_src = "/".join(p for p in (svg_link_prefix, "legend-light.svg") if p)
    legend_dark_src = "/".join(p for p in (svg_link_prefix, "legend-dark.svg") if p)

    configs = set()
    if os.path.isdir(artifacts_dir):
        for entry in os.listdir(artifacts_dir):
            full = os.path.join(artifacts_dir, entry)
            if not os.path.isdir(full):
                continue
            m = re.match(
                r"^(?:de1-soc-synthesis-metrics-diff|ecp5-synthesis-metrics-diff|hardening-metrics-diff|benchmarks-metrics-diff)-(.+)$",
                entry,
            )
            if m:
                configs.add(m.group(1))

    sorted_configs = sorted(configs)
    lines: List[str] = [
        "## \U0001f4ca Synthesis, Hardening & Benchmark Report Summary Diff",
        "",
        svg_table.render_picture_embed(
            legend_light_src, legend_dark_src, legend_w, legend_h, "Metrics diff legend"
        ),
        "",
    ]

    def append_subsection(heading: str, content: str, *, collapsed: bool = False) -> None:
        if collapsed:
            lines.append("<details>")
            lines.append(f"<summary><h5>{heading}</h5></summary>")
            lines.append("")
            lines.append(content)
            lines.append("")
            lines.append("</details>")
            lines.append("")
        else:
            lines.append(f"##### {heading}")
            lines.append("")
            lines.append(content)
            lines.append("")

    if not sorted_configs:
        lines.append("*No metrics diff artifacts found*")
        lines.append("")
    else:
        for idx, config in enumerate(sorted_configs):
            if idx > 0:
                lines.append("---")
                lines.append("")
            lines.append("<details open>")
            lines.append(f"<summary><h3><code>{config}</code></h3></summary>")
            lines.append("")

            de1_dir = os.path.join(artifacts_dir, f"de1-soc-synthesis-metrics-diff-{config}")
            if os.path.isdir(de1_dir):
                lines.append("#### DE1-SoC Synthesis")
                lines.append("")
                for heading, fname, collapsed in (
                    ("Fitter Summary", "fitter_summary.md", False),
                    ("Fitter Resource Utilization by Entity", "fitter_by_entity.md", True),
                    ("Timing Analysis Summary", "timing_summary.md", False),
                ):
                    append_subsection(
                        heading,
                        read_and_relocate_md(
                            os.path.join(de1_dir, fname),
                            de1_dir,
                            svg_dir,
                            f"{config}/de1-soc",
                            svg_link_prefix,
                        ),
                        collapsed=collapsed,
                    )

            ecp5_dir = os.path.join(artifacts_dir, f"ecp5-synthesis-metrics-diff-{config}")
            if os.path.isdir(ecp5_dir):
                lines.append("#### ECP5 Synthesis (LFE5U-25F-7BG256I)")
                lines.append("")
                for heading, fname, collapsed in (
                    ("PnR Summary", "pnr_summary.md", False),
                    ("Utilization by Entity", "pnr_by_entity.md", False),
                    ("Timing Summary", "timing_summary.md", False),
                ):
                    append_subsection(
                        heading,
                        read_and_relocate_md(
                            os.path.join(ecp5_dir, fname),
                            ecp5_dir,
                            svg_dir,
                            f"{config}/ecp5",
                            svg_link_prefix,
                        ),
                        collapsed=collapsed,
                    )

            harden_dir = os.path.join(artifacts_dir, f"hardening-metrics-diff-{config}")
            if os.path.isdir(harden_dir):
                lines.append("#### Nangate45 Hardening")
                lines.append("")
                for heading, fname, collapsed in (
                    ("Utilization by Entity", "hardening_utilization.md", False),
                    ("Gate Breakdown", "hardening_gate_breakdown.md", True),
                ):
                    append_subsection(
                        heading,
                        read_and_relocate_md(
                            os.path.join(harden_dir, fname),
                            harden_dir,
                            svg_dir,
                            f"{config}/hardening",
                            svg_link_prefix,
                        ),
                        collapsed=collapsed,
                    )

                lines.append("#### Nangate45 Place & Route (OpenROAD)")
                lines.append("")
                for heading, fname, collapsed in (
                    ("Timing, Area & Power (OpenSTA)", "pnr_timing.md", False),
                    ("Utilization by Hierarchy", "pnr_utilization.md", True),
                    ("Gate Breakdown", "pnr_gate_breakdown.md", True),
                ):
                    append_subsection(
                        heading,
                        read_and_relocate_md(
                            os.path.join(harden_dir, fname),
                            harden_dir,
                            svg_dir,
                            f"{config}/hardening",
                            svg_link_prefix,
                        ),
                        collapsed=collapsed,
                    )

            bench_dir = os.path.join(artifacts_dir, f"benchmarks-metrics-diff-{config}")
            if os.path.isdir(bench_dir):
                lines.append("#### Benchmarks (CPI / Cycles)")
                lines.append("")
                for heading, fname, collapsed in (
                    ("CoreMark", "coremark.md", False),
                    ("Embench-IoT", "embench.md", False),
                ):
                    append_subsection(
                        heading,
                        read_and_relocate_md(
                            os.path.join(bench_dir, fname),
                            bench_dir,
                            svg_dir,
                            f"{config}/benchmarks",
                            svg_link_prefix,
                        ),
                        collapsed=collapsed,
                    )

            lines.append("</details>")
            lines.append("")

    lines.append("---")
    lines.append(
        f"*Comparing synthesis, hardening & benchmark results from {args.base_label} vs. {args.head_label}*"
    )
    lines.append("")

    write_file(args.output, "\n".join(lines))


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Generate structured SVG+Markdown metrics diff reports.")
    sub = p.add_subparsers(dest="command", required=True)

    p_de1 = sub.add_parser("de1-soc", help="Diff DE1-SoC Quartus reports.")
    p_de1.add_argument("--base-dir", default="", help="Base branch Quartus reports directory.")
    p_de1.add_argument("--pr-dir", required=True, help="PR/current Quartus reports directory.")
    p_de1.add_argument("--out-dir", required=True, help="Output directory for per-report .md and .svg files.")
    p_de1.set_defaults(func=cmd_de1_soc)

    p_ecp5 = sub.add_parser("ecp5", help="Diff ECP5 Trellis/nextpnr reports.")
    p_ecp5.add_argument("--base-dir", default="", help="Base branch ECP5 reports directory.")
    p_ecp5.add_argument("--pr-dir", required=True, help="PR/current ECP5 reports directory.")
    p_ecp5.add_argument("--out-dir", required=True, help="Output directory for per-report .md and .svg files.")
    p_ecp5.set_defaults(func=cmd_ecp5)

    p_h = sub.add_parser("hardening", help="Diff Nangate45 hardening & PnR reports.")
    p_h.add_argument("--base-dir", default="", help="Base branch hardening reports directory.")
    p_h.add_argument("--pr-dir", required=True, help="PR/current hardening reports directory.")
    p_h.add_argument("--out-dir", required=True, help="Output directory for per-report .md and .svg files.")
    p_h.set_defaults(func=cmd_hardening)

    p_b = sub.add_parser("benchmarks", help="Diff CoreMark & Embench-IoT benchmark reports.")
    p_b.add_argument("--base-dir", default="", help="Base branch benchmark reports directory.")
    p_b.add_argument("--pr-dir", required=True, help="PR/current benchmark reports directory.")
    p_b.add_argument("--out-dir", required=True, help="Output directory for per-report .md and .svg files.")
    p_b.set_defaults(func=cmd_benchmarks)

    p_agg = sub.add_parser("aggregate", help="Aggregate per-config diff directories into one report.")
    p_agg.add_argument("--artifacts-dir", default="metrics-diff", help="Directory containing per-config diff dirs.")
    p_agg.add_argument("--output", default="comparison.md", help="Combined Markdown output path.")
    p_agg.add_argument("--svg-dir", default="", help="Sibling directory for aggregated SVG assets (default: <output-stem>-svgs).")
    p_agg.add_argument("--image-base-url", default="", help="Optional URL prefix for SVG image links (default: relative path).")
    p_agg.add_argument("--base-label", default="main branch", help="Label for baseline in footer.")
    p_agg.add_argument("--head-label", default="this PR", help="Label for compared version in footer.")
    p_agg.set_defaults(func=cmd_aggregate)

    return p


def main(argv: Optional[List[str]] = None) -> None:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
