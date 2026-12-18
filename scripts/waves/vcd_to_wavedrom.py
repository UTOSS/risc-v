#!/usr/bin/env python3
"""Generate WaveDrom JSON timing diagrams directly from simulation VCD files.

Usage:
    vcd_to_wavedrom.py <spec.json> <input.vcd> <output.json>

Each spec JSON describes:
  - clock: VCD hierarchical path of the clock signal (e.g. "fetch_stall_tb.clk")
  - cycles: [start, end] inclusive 0-based rising-edge cycle indices to capture
  - pc_mem_trace (optional): {"pc": "...", "instr": "..."} to record pc -> instr_word
    fetches from the VCD so downstream stages carrying only PC (e.g. ID/EX) can
    be disassembled to actual mnemonics
  - head: WaveDrom head object (e.g. {"text": "...", "tick": 0})
  - config: WaveDrom config object (e.g. {"hscale": 4})
  - lanes: list of lane specs (or {} spacer, or ["Group Name", lane, ...])
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from riscv_disasm import disassemble


def _parse_signal_ref(ref: str) -> tuple[str, int | None, int | None]:
    """Parse 'a.b.sig' or 'a.b.sig[hi:lo]' into (path, hi, lo)."""
    m = re.match(r"^(.+)\[(\d+):(\d+)\]$", ref)
    if m:
        return m.group(1), int(m.group(2)), int(m.group(3))
    m1 = re.match(r"^(.+)\[(\d+)\]$", ref)
    if m1:
        idx = int(m1.group(2))
        return m1.group(1), idx, idx
    return ref, None, None


def _bits_to_int(bits: str) -> int | None:
    if not bits or any(c in "xXzZ" for c in bits):
        return None
    return int(bits, 2)


def _slice_bits(bits: str, width: int, hi: int | None, lo: int | None) -> str:
    padded = bits.rjust(width, "0" if bits and bits[0] not in "xXzZ" else bits[0])
    if hi is None or lo is None:
        return padded
    # MSB is index 0 in string, corresponding to bit (width - 1)
    start = width - 1 - hi
    end = width - lo
    return padded[start:end]


class VcdTrace:
    """Lightweight pure-Python VCD sampler producing per-rising-edge snapshots."""

    def __init__(self, vcd_path: Path, clock_signal: str, wanted_signals: set[str]):
        self.clock_signal = clock_signal
        self.widths: dict[str, int] = {}
        self.cycles: list[dict[str, str]] = []
        self._parse(vcd_path, wanted_signals | {clock_signal})

    def _parse(self, vcd_path: Path, needed: set[str]) -> None:
        sym_to_paths: dict[str, list[str]] = {}
        path_to_sym: dict[str, str] = {}
        scope: list[str] = []

        with vcd_path.open("r", encoding="utf-8", errors="replace") as f:
            # 1. Header
            for line in f:
                toks = line.strip().split()
                if not toks:
                    continue
                if toks[0] == "$scope":
                    scope.append(toks[2])
                elif toks[0] == "$upscope":
                    scope.pop()
                elif toks[0] == "$var":
                    width = int(toks[2])
                    sym = toks[3]
                    name = toks[4]
                    full = ".".join(scope + [name])
                    if full in needed:
                        sym_to_paths.setdefault(sym, []).append(full)
                        path_to_sym[full] = sym
                        self.widths[full] = width
                elif toks[0] == "$enddefinitions":
                    break

            missing = sorted(needed - set(path_to_sym))
            if missing:
                raise KeyError(
                    f"Signal(s) not found in {vcd_path}: {', '.join(missing)}"
                )

            clk_sym = path_to_sym[self.clock_signal]
            state: dict[str, str] = {sym: "x" for sym in sym_to_paths}
            prev_clk = "0"
            saw_time = False

            def flush_timestamp() -> None:
                nonlocal prev_clk
                cur_clk = state[clk_sym]
                if prev_clk == "0" and cur_clk == "1":
                    snap: dict[str, str] = {}
                    for sym, paths in sym_to_paths.items():
                        val = state[sym]
                        for p in paths:
                            snap[p] = val
                    self.cycles.append(snap)
                prev_clk = cur_clk

            # 2. Value changes
            for line in f:
                s = line.strip()
                if not s or s.startswith("$"):
                    continue
                if s[0] == "#":
                    if saw_time:
                        flush_timestamp()
                    saw_time = True
                elif s[0] in "01xXzZ":
                    sym = s[1:]
                    if sym in state:
                        state[sym] = s[0].lower()
                elif s[0] in "bB":
                    parts = s[1:].split()
                    if len(parts) == 2 and parts[1] in state:
                        state[parts[1]] = parts[0].lower()

            if saw_time:
                flush_timestamp()

    def get_bits(self, cycle_idx: int, signal_ref: str) -> str:
        path, hi, lo = _parse_signal_ref(signal_ref)
        raw = self.cycles[cycle_idx][path]
        return _slice_bits(raw, self.widths[path], hi, lo)

    def get_int(self, cycle_idx: int, signal_ref: str) -> int | None:
        return _bits_to_int(self.get_bits(cycle_idx, signal_ref))


def _collect_signals(lanes: list[Any], out: set[str]) -> None:
    for item in lanes:
        if isinstance(item, list):
            _collect_signals(item[1:], out)
        elif isinstance(item, dict) and item:
            for key in ("signal", "prev_stage_signal", "flush_signal", "stall_signal", "reset_signal"):
                if key in item:
                    out.add(_parse_signal_ref(item[key])[0])
            cond = item.get("only_when")
            if isinstance(cond, dict) and "signal" in cond:
                out.add(_parse_signal_ref(cond["signal"])[0])
            flushed = item.get("flushed_when")
            if isinstance(flushed, dict) and "signal" in flushed:
                out.add(_parse_signal_ref(flushed["signal"])[0])


def _eval_condition(trace: VcdTrace, cycle_idx: int, cond: dict[str, Any]) -> bool:
    val = trace.get_int(cycle_idx, cond["signal"])
    if val is None:
        return False
    if "eq" in cond:
        return val == cond["eq"]
    if "not_eq" in cond:
        return val != cond["not_eq"]
    return bool(val)


def _trace_pipe_stage(trace: VcdTrace, lane: dict[str, Any]) -> list[tuple[int | None, bool]]:
    """Propagate a 32-bit instruction through a pipeline register (e.g. IF/ID -> ID/EX).

    Returns a list of (instr_word, was_flushed) indexed by VCD cycle index.
    """
    prev_sig = lane["prev_stage_signal"]
    flush_sig = lane.get("flush_signal")
    stall_sig = lane.get("stall_signal")
    reset_sig = lane.get("reset_signal")

    history: list[tuple[int | None, bool]] = []
    cur_word: int | None = 0
    cur_flushed = False
    for c in range(len(trace.cycles)):
        if c == 0:
            history.append((0, False))
            continue
        rst = trace.get_int(c - 1, reset_sig) if reset_sig else 0
        fl = trace.get_int(c - 1, flush_sig) if flush_sig else 0
        st = trace.get_int(c - 1, stall_sig) if stall_sig else 0
        if rst:
            cur_word, cur_flushed = 0, False
        elif fl:
            cur_word, cur_flushed = 0, True
        elif not st:
            cur_word = trace.get_int(c - 1, prev_sig)
            cur_flushed = False
        history.append((cur_word, cur_flushed))
    return history


def _format_value(
    trace: VcdTrace,
    cycle_idx: int,
    lane: dict[str, Any],
    pipe_history: list[tuple[int | None, bool]] | None = None,
) -> tuple[str, str | None]:
    """Return (wave_kind, data_label) where wave_kind is '0', '1', 'x', or '='."""
    if "only_when" in lane and not _eval_condition(trace, cycle_idx, lane["only_when"]):
        return "x", None

    fmt = lane.get("format", "hex")

    if fmt == "pipe_stage_instr":
        assert pipe_history is not None
        word, was_flushed = pipe_history[cycle_idx]
        if word is None:
            return "x", None
        zero_label = lane.get("flushed_label", "bubble") if was_flushed else lane.get("zero_label", "bubble")
        return "=", disassemble(word, zero_label=zero_label)

    val = trace.get_int(cycle_idx, lane["signal"])
    if val is None:
        return "x", None

    if fmt == "bit":
        return ("1" if val else "0"), None

    if fmt == "hex":
        digits = lane.get("digits", 3)
        return "=", f"0x{val:0{digits}x}"

    if fmt == "enum":
        mapping = lane["enum"]
        return "=", mapping.get(str(val), f"0x{val:x}")

    if fmt == "instr":
        zero_label = lane.get("zero_label", "bubble")
        if val == 0 and "flushed_when" in lane:
            prev_idx = cycle_idx - 1
            if prev_idx >= 0 and _eval_condition(trace, prev_idx, lane["flushed_when"]):
                zero_label = lane.get("flushed_label", "flushed")
        return "=", disassemble(val, zero_label=zero_label)

    raise ValueError(f"Unsupported lane format: {fmt!r}")


def _encode_wave(samples: list[tuple[str, str | None]]) -> tuple[str, list[str]]:
    wave_chars: list[str] = []
    data: list[str] = []
    prev: tuple[str, str | None] | None = None

    for kind, label in samples:
        if prev is not None and (kind, label) == prev:
            wave_chars.append(".")
        else:
            wave_chars.append(kind)
            if kind == "=":
                assert label is not None
                data.append(label)
        prev = (kind, label)

    return "".join(wave_chars), data


def _build_lane(
    trace: VcdTrace,
    cycle_indices: list[int],
    lane: dict[str, Any],
) -> dict[str, Any]:
    if not lane:
        return {}
    if lane.get("kind") == "clock":
        return {"name": lane["name"], "wave": "p" + "." * (len(cycle_indices) - 1)}

    pipe_hist = _trace_pipe_stage(trace, lane) if lane.get("format") == "pipe_stage_instr" else None
    samples = [_format_value(trace, c, lane, pipe_hist) for c in cycle_indices]
    wave, data = _encode_wave(samples)
    out: dict[str, Any] = {"name": lane["name"], "wave": wave}
    if data:
        out["data"] = data
    if "node" in lane:
        out["node"] = lane["node"]
    return out


def _build_signals(
    trace: VcdTrace,
    cycle_indices: list[int],
    lanes: list[Any],
) -> list[Any]:
    result: list[Any] = []
    for item in lanes:
        if isinstance(item, list):
            group_name = item[0]
            children = _build_signals(trace, cycle_indices, item[1:])
            result.append([group_name, *children])
        elif isinstance(item, dict):
            result.append(_build_lane(trace, cycle_indices, item))
        else:
            raise TypeError(f"Unexpected lane entry: {item!r}")
    return result


def generate_wavedrom(spec: dict[str, Any], vcd_path: Path) -> dict[str, Any]:
    needed: set[str] = set()
    _collect_signals(spec["lanes"], needed)

    trace = VcdTrace(vcd_path, spec["clock"], needed)

    start, end = spec["cycles"]
    if end >= len(trace.cycles):
        raise IndexError(
            f"Spec requests cycles [{start}..{end}], but VCD only has {len(trace.cycles)} rising edges"
        )
    cycle_indices = list(range(start, end + 1))

    doc: dict[str, Any] = {
        "signal": _build_signals(trace, cycle_indices, spec["lanes"]),
    }
    if "edge" in spec:
        doc["edge"] = spec["edge"]
    if "head" in spec:
        doc["head"] = spec["head"]
    if "foot" in spec:
        doc["foot"] = spec["foot"]
    if "config" in spec:
        doc["config"] = spec["config"]
    return doc


def main() -> None:
    if len(sys.argv) != 4:
        sys.exit(f"Usage: {sys.argv[0]} <spec.json> <input.vcd> <output.json>")
    spec_path = Path(sys.argv[1])
    vcd_path = Path(sys.argv[2])
    out_path = Path(sys.argv[3])

    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    doc = generate_wavedrom(spec, vcd_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
