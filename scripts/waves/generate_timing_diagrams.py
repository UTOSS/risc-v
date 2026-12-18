#!/usr/bin/env python3
"""Discover SV testbenches with `WAVEDROM_BEGIN(...) declarations, simulate them,
and generate WaveDrom JSON timing diagrams from their VCDs.

Usage:
    generate_timing_diagrams.py [--tb-dir DIR] [--out-dir DIR] [--target NAME ...]
    generate_timing_diagrams.py --list [--tb-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from vcd_to_wavedrom import generate_wavedrom

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TB_DIR = REPO_ROOT / "test" / "sv"
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "diagrams" / "timing"
WAVES_BUILD_ROOT = REPO_ROOT / "test" / "sv" / "build" / "waves"

WAVEDROM_BEGIN_RE = re.compile(
    r'`WAVEDROM_BEGIN\s*\(\s*"([^"]+)"\s*,\s*"([^"]+)"'
)


def discover_testbenches(tb_dir: Path) -> list[tuple[str, str, Path]]:
    """Return sorted list of (target_name, isa_config, tb_path) for TBs declaring `WAVEDROM_BEGIN."""
    found: list[tuple[str, str, Path]] = []
    skip_dirs = {"build", "out", "vcd"}
    for path in sorted(tb_dir.rglob("*_tb.sv")):
        if any(part in skip_dirs for part in path.relative_to(tb_dir).parts):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for m in WAVEDROM_BEGIN_RE.finditer(text):
            found.append((m.group(1), m.group(2), path))
    found.sort(key=lambda item: item[0])
    return found


def _make_query(target: str, isa_config: str) -> list[str]:
    out = subprocess.check_output(
        ["make", "-s", "--no-print-directory", "-C", str(REPO_ROOT), f"UTOSS_RISCV_CONFIG={isa_config}", target],
        text=True,
    )
    return out.split()


def _needs_rebuild(binary: Path, deps: list[Path]) -> bool:
    if not binary.exists():
        return True
    bin_mtime = binary.stat().st_mtime
    return any(p.stat().st_mtime > bin_mtime for p in deps if p.exists())


def _build_and_run_tb(
    tb_path: Path, isa_config: str, srcs: list[str], defines: list[str]
) -> tuple[Path, Path]:
    tb_rel = str(tb_path.relative_to(REPO_ROOT))
    tb_mod = tb_path.stem
    mdir = WAVES_BUILD_ROOT / isa_config / tb_mod
    vcd_dir = WAVES_BUILD_ROOT / isa_config / "vcd"
    spec_dir = WAVES_BUILD_ROOT / isa_config / "specs"
    binary = mdir / f"{tb_mod}_sim"
    vcd_path = vcd_dir / f"{tb_mod}.vcd"
    spec_path = spec_dir / f"{tb_mod}.spec.json"

    dep_paths = [
        *(REPO_ROOT / s for s in srcs),
        *(REPO_ROOT / "src").rglob("*.svh"),
        tb_path,
        REPO_ROOT / "test" / "sv" / "utils.svh",
        REPO_ROOT / "test" / "sv" / "wavedrom.svh",
    ]
    if _needs_rebuild(binary, dep_paths):
        mdir.mkdir(parents=True, exist_ok=True)
        cmd = [
            "verilator",
            "-Wall",
            "--binary",
            "--trace",
            "--timing",
            "-sv",
            "-cc",
            "-O3",
            "-CFLAGS",
            "-Wno-unknown-warning-option",
            *defines,
            "-DTESTBENCH",
            "--top-module",
            tb_mod,
            "--Mdir",
            str(mdir),
            "-o",
            binary.name,
            *srcs,
            tb_rel,
        ]
        print(f"[BUILD] {tb_mod} ({isa_config})...")
        subprocess.run(cmd, cwd=REPO_ROOT, check=True)

    vcd_dir.mkdir(parents=True, exist_ok=True)
    spec_dir.mkdir(parents=True, exist_ok=True)
    for stale in (vcd_path, spec_path):
        if stale.exists():
            stale.unlink()

    print(f"[SIM]   {tb_mod} ({isa_config})")
    subprocess.run(
        [str(binary), f"+VCD_PATH={vcd_dir}", f"+WAVEDROM_SPEC={spec_path}"],
        cwd=REPO_ROOT,
        check=True,
    )
    if not vcd_path.exists():
        raise FileNotFoundError(f"Expected VCD was not generated: {vcd_path}")
    if not spec_path.exists():
        raise FileNotFoundError(f"Expected WaveDrom spec was not generated: {spec_path}")
    return vcd_path, spec_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tb-dir", type=Path, default=DEFAULT_TB_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--target", action="append", default=[], help="Specific diagram target(s) to generate")
    parser.add_argument("--list", action="store_true", help="Print discovered diagram target names and exit")
    parser.add_argument("--clean", action="store_true", help="Clean cached wave simulation builds first")
    args = parser.parse_args()

    discovered = discover_testbenches(args.tb_dir)
    if args.list:
        print(" ".join(name for name, _, _ in discovered))
        return

    if args.clean and WAVES_BUILD_ROOT.exists():
        shutil.rmtree(WAVES_BUILD_ROOT)

    if args.target:
        wanted = set(args.target)
        discovered = [item for item in discovered if item[0] in wanted]
        if not discovered:
            sys.exit(f"No matching WaveDrom testbenches found for: {', '.join(sorted(wanted))}")

    config_cache: dict[str, tuple[list[str], list[str]]] = {}

    for target_name, isa_config, tb_path in discovered:
        if isa_config not in config_cache:
            srcs = _make_query("print_srcs", isa_config)
            defines = _make_query("print_verilator_defines", isa_config)
            config_cache[isa_config] = (srcs, defines)
        srcs, defines = config_cache[isa_config]

        vcd_path, spec_path = _build_and_run_tb(tb_path, isa_config, srcs, defines)
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        doc = generate_wavedrom(spec, vcd_path)
        out_path = args.out_dir / f"{target_name}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        print(f"[JSON]  {tb_path.relative_to(REPO_ROOT)} -> {out_path.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
