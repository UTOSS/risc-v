#!/usr/bin/env python3
"""
Parse Intel Quartus DE1-SoC fit/STA summaries and fitter utilization CSV into
the unified utoss-risc-v `metrics.json` format.
"""

import argparse
import csv
import os
from pathlib import Path
import re
import sys
from typing import Dict, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts" / "metrics"))
from unified_metrics import build_metrics_payload, write_metrics_json


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Parse Quartus DE1-SoC metrics into unified metrics.json.")
    p.add_argument("--fit-summary", required=True, help="Path to <project>.fit.summary")
    p.add_argument("--sta-summary", required=True, help="Path to <project>.sta.summary")
    p.add_argument("--fitter-csv", required=True, help="Path to fitter_utilization.csv")
    p.add_argument("--sdc", default=None, help="Optional SDC file to read clock periods")
    p.add_argument("--metrics-json", required=True, help="Output unified metrics JSON path")
    p.add_argument(
        "--isa",
        default=os.environ.get("UTOSS_RISCV_CONFIG", "RV32I"),
        help="ISA config label recorded in unified metrics JSON",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=int(os.environ.get("PNR_SEED", "1") or "1"),
        help="PnR seed recorded in unified metrics JSON",
    )
    return p.parse_args()


def _parse_num(raw: str) -> Optional[float]:
    m = re.match(r"^\s*([+-]?[\d,]+(?:\.\d+)?)", raw or "")
    return float(m.group(1).replace(",", "")) if m else None


def _parse_used_avail(raw: str) -> Tuple[Optional[float], Optional[float]]:
    parts = (raw or "").split("/", 1)
    used = _parse_num(parts[0])
    avail = _parse_num(parts[1]) if len(parts) > 1 else None
    return used, avail


def parse_sdc_clock_periods(sdc_path: Optional[str]) -> Dict[str, float]:
    """Extract base and generated clock periods (ns) from the Quartus SDC file."""
    periods: Dict[str, float] = {}
    if not sdc_path or not os.path.isfile(sdc_path):
        return periods

    text = Path(sdc_path).read_text(encoding="utf-8", errors="replace")
    # create_clock -name {CLOCK_50} -period 20.000 [get_ports {CLOCK_50}]
    for m in re.finditer(
        r"create_clock\b[^\n]*?-name\s+\{?([^\s\}]+)\}?[^\n]*?-period\s+([\d.]+)",
        text,
    ):
        periods[m.group(1)] = float(m.group(2))

    # create_generated_clock -name {clk_5mhz} -source [get_ports {CLOCK_50}] -divide_by 10 ...
    for m in re.finditer(
        r"create_generated_clock\b[^\n]*?-name\s+\{?([^\s\}]+)\}?[^\n]*?-source\s+\[[^\]]*\{?([^\s\}\]]+)\}?[^\]]*\][^\n]*?-divide_by\s+([\d.]+)",
        text,
    ):
        name, src, div_by = m.group(1), m.group(2), float(m.group(3))
        if src in periods and div_by > 0:
            periods[name] = periods[src] * div_by

    return periods


def parse_fit_summary(path: str) -> Tuple[Dict[str, str], Dict[str, Tuple[Optional[float], Optional[float]]]]:
    meta: Dict[str, str] = {}
    nums: Dict[str, Tuple[Optional[float], Optional[float]]] = {}
    if not os.path.isfile(path):
        return meta, nums

    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if not k:
            continue
        if k in ("Family", "Device", "Revision Name", "Top-level Entity Name", "Timing Models", "Quartus Prime Version"):
            meta[k] = v
            continue
        used, avail = _parse_used_avail(v)
        if used is not None:
            nums[k] = (used, avail)
    return meta, nums


def parse_sta_summary(path: str) -> Dict[str, Dict[str, float]]:
    rows: Dict[str, Dict[str, float]] = {}
    if not os.path.isfile(path):
        return rows
    current_type: Optional[str] = None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s.startswith("Type"):
            current_type = s.split(":", 1)[1].strip()
            rows.setdefault(current_type, {})
        elif current_type and (s.startswith("Slack") or s.startswith("TNS")):
            k, v = s.split(":", 1)
            val = _parse_num(v)
            if val is not None:
                rows[current_type][k.strip().lower() + "_ns"] = val
    return rows


def normalize_quartus_hierarchy(full_name: str) -> str:
    """Convert `|top|utoss_riscv:core|ALU:alu` -> `top.core.alu`."""
    parts = [p.strip() for p in (full_name or "").split("|") if p.strip()]
    canonical = []
    for part in parts:
        # Quartus formats instantiated blocks as `module_name:inst_name`
        inst = part.split(":", 1)[1] if ":" in part else part
        canonical.append(inst)
    return ".".join(canonical)


def parse_fitter_csv(path: str) -> Dict[str, Dict[str, float]]:
    hier: Dict[str, Dict[str, float]] = {}
    if not os.path.isfile(path):
        return hier
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        for row in csv.DictReader(f):
            full_name = (row.get("Full Hierarchy Name") or "").strip()
            if not full_name:
                continue
            node = normalize_quartus_hierarchy(full_name)
            if not node:
                continue
            hier[node] = {
                "alms": _parse_num(row.get("ALMs needed [=A-B+C]", "")) or 0.0,
                "aluts": int(_parse_num(row.get("Combinational ALUTs", "")) or 0),
                "registers": int(_parse_num(row.get("Dedicated Logic Registers", "")) or 0),
                "memory_bits": int(_parse_num(row.get("Block Memory Bits", "")) or 0),
                "ram_blocks": int(_parse_num(row.get("M10Ks", "")) or 0),
                "dsp_blocks": int(_parse_num(row.get("DSP Blocks", "")) or 0),
            }
    return hier


def _extract_clock_name(sta_type: str) -> Optional[str]:
    m = re.search(r"'([^']+)'", sta_type)
    return m.group(1) if m else None


def main() -> int:
    args = parse_args()
    if not os.path.isfile(args.fit_summary):
        print(f"Error: fit summary not found: {args.fit_summary}", file=sys.stderr)
        return 1

    meta, fit_nums = parse_fit_summary(args.fit_summary)
    sta_rows = parse_sta_summary(args.sta_summary)
    clock_periods = parse_sdc_clock_periods(args.sdc)
    hier = parse_fitter_csv(args.fitter_csv)

    # Pick primary timing summary: prefer Slow Setup on core clock (`clk_5mhz`),
    # otherwise worst Slow Setup entry.
    slow_setups = [
        (t, vals) for t, vals in sta_rows.items() if "Slow" in t and "Setup" in t and "slack_ns" in vals
    ]
    chosen_setup = next((item for item in slow_setups if "clk_5mhz" in item[0]), None)
    if chosen_setup is None and slow_setups:
        chosen_setup = min(slow_setups, key=lambda item: item[1]["slack_ns"])

    primary_clk = _extract_clock_name(chosen_setup[0]) if chosen_setup else None
    setup_wns = chosen_setup[1].get("slack_ns") if chosen_setup else None
    setup_tns = chosen_setup[1].get("tns_ns") if chosen_setup else None

    # Matching Slow Hold for the same clock (or worst Slow Hold)
    slow_holds = [
        (t, vals) for t, vals in sta_rows.items() if "Slow" in t and "Hold" in t and "slack_ns" in vals
    ]
    chosen_hold = (
        next((item for item in slow_holds if primary_clk and f"'{primary_clk}'" in item[0]), None)
        if primary_clk
        else None
    )
    if chosen_hold is None and slow_holds:
        chosen_hold = min(slow_holds, key=lambda item: item[1]["slack_ns"])
    hold_wns = chosen_hold[1].get("slack_ns") if chosen_hold else None
    hold_tns = chosen_hold[1].get("tns_ns") if chosen_hold else None

    clk_period = clock_periods.get(primary_clk) if primary_clk else None
    if clk_period is None and primary_clk:
        # Sensible fallback matching utoss-risc-v.sdc when --sdc isn't provided
        clk_period = 200.0 if primary_clk == "clk_5mhz" else (20.0 if primary_clk == "CLOCK_50" else None)

    min_period = (clk_period - setup_wns) if (clk_period is not None and setup_wns is not None) else None
    fmax_mhz = (1000.0 / min_period) if (min_period is not None and min_period > 0) else None

    def get_pair(key: str) -> Tuple[Optional[int], Optional[int]]:
        used, avail = fit_nums.get(key, (None, None))
        return (int(used) if used is not None else None, int(avail) if avail is not None else None)

    alms, alms_avail = get_pair("Logic utilization (in ALMs)")
    regs, _ = get_pair("Total registers")
    mem_bits, mem_bits_avail = get_pair("Total block memory bits")
    ram_blocks, ram_blocks_avail = get_pair("Total RAM Blocks")
    dsp_blocks, dsp_blocks_avail = get_pair("Total DSP Blocks")
    pins, pins_avail = get_pair("Total pins")

    metrics = {
        "alms": alms,
        "alms_avail": alms_avail,
        "registers": regs,
        "memory_bits": mem_bits,
        "memory_bits_avail": mem_bits_avail,
        "ram_blocks": ram_blocks,
        "ram_blocks_avail": ram_blocks_avail,
        "dsp_blocks": dsp_blocks,
        "dsp_blocks_avail": dsp_blocks_avail,
        "pins": pins,
        "pins_avail": pins_avail,
        "primary_clock": primary_clk,
        "clock_period_ns": round(clk_period, 4) if clk_period is not None else None,
        "min_period_ns": round(min_period, 4) if min_period is not None else None,
        "fmax_mhz": round(fmax_mhz, 4) if fmax_mhz is not None else None,
        "setup_wns_ns": round(setup_wns, 4) if setup_wns is not None else None,
        "setup_tns_ns": round(setup_tns, 4) if setup_tns is not None else None,
        "hold_wns_ns": round(hold_wns, 4) if hold_wns is not None else None,
        "hold_tns_ns": round(hold_tns, 4) if hold_tns is not None else None,
    }

    fit_detail = {
        k: {"used": u, "available": a} if a is not None else {"used": u}
        for k, (u, a) in fit_nums.items()
    }
    payload = build_metrics_payload(
        flow="de1-soc",
        config={
            "isa": args.isa,
            "family": meta.get("Family", "Cyclone V"),
            "device": meta.get("Device", "5CSEMA5F31C6"),
            "seed": args.seed,
        },
        metrics=metrics,
        hierarchy=hier,
        details={
            "fit_summary": fit_detail,
            "sta_summary": sta_rows,
            "clock_periods_ns": clock_periods,
        },
    )
    write_metrics_json(args.metrics_json, payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
