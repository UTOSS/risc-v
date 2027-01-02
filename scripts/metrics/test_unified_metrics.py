#!/usr/bin/env python3
"""Unit tests for the unified v1 metrics.json schema and all flow emitters."""

import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

import unified_metrics as um

REPO_ROOT = Path(__file__).resolve().parents[2]


class TestUnifiedMetricsSchema(unittest.TestCase):
    def test_build_validate_roundtrip_and_flatten(self):
        payload = um.build_metrics_payload(
            flow="hardening",
            config={"isa": "RV32I", "pdk": "nangate45"},
            metrics={"fmax_mhz": 220.5, "std_cell_area_um2": 70000.0, "bad_inf": float("inf")},
            hierarchy={
                "top": {"cells": 1000, "area_um2": 70000.0},
                "top.core.bp": {"cells": 200, "area_um2": 6000.0},
            },
            details={"notes": "ok"},
        )
        self.assertIsNone(payload["metrics"]["bad_inf"])
        um.validate_metrics_payload(payload)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "metrics.json"
            um.write_metrics_json(out, payload)
            loaded = um.load_metrics_json(out)
            self.assertEqual(loaded, payload)

        flat = um.flatten_metrics(payload, prefix="n45", hierarchy_suffixes=("bp",))
        self.assertEqual(flat["n45_fmax_mhz"], 220.5)
        self.assertEqual(flat["n45_bp_cells"], 200)
        self.assertEqual(flat["n45_bp_area_um2"], 6000.0)

    def test_validation_rejects_invalid_payloads(self):
        with self.assertRaises(ValueError):
            um.validate_metrics_payload({"schema_version": 99, "flow": "ecp5", "config": {}, "metrics": {"a": 1}})
        with self.assertRaises(ValueError):
            um.validate_metrics_payload({"schema_version": 1, "flow": "unknown", "config": {}, "metrics": {"a": 1}})
        with self.assertRaises(ValueError):
            um.validate_metrics_payload({"schema_version": 1, "flow": "ecp5", "config": {}, "metrics": {}})
        with self.assertRaises(ValueError):
            um.validate_metrics_payload(
                {"schema_version": 1, "flow": "ecp5", "config": {}, "metrics": {"nested": {"x": 1}}}
            )


class TestHardeningEmitters(unittest.TestCase):
    def test_pre_pnr_metrics_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            stats_path = tmp_path / "stats.json"
            stats_path.write_text(
                json.dumps(
                    {
                        "modules": {
                            "\\top": {
                                "num_cells_by_type": {
                                    "AND2_X1": {"count": 10, "area": 10.5},
                                    "DFF_X1": {"count": 4, "area": 18.0},
                                }
                            },
                            "\\utoss_riscv$top.core": {
                                "num_cells_by_type": {
                                    "AND2_X1": {"count": 8, "area": 8.4},
                                    "DFF_X1": {"count": 4, "area": 18.0},
                                }
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )
            out_json = tmp_path / "synth_metrics.json"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "envs/hardening/scripts/parse_metrics.py"),
                    "--json",
                    str(stats_path),
                    "--csv",
                    str(tmp_path / "util.csv"),
                    "--pretty",
                    str(tmp_path / "util.txt"),
                    "--gates",
                    str(tmp_path / "gates.txt"),
                    "--metrics-json",
                    str(out_json),
                    "--isa",
                    "RV32I",
                ],
                check=True,
                capture_output=True,
            )
            data = um.load_metrics_json(out_json)
            self.assertEqual(data["flow"], "hardening_pre_pnr")
            self.assertEqual(data["config"]["isa"], "RV32I")
            self.assertEqual(data["metrics"]["total_cells"], 14)
            self.assertAlmostEqual(data["metrics"]["total_area_um2"], 28.5)
            self.assertEqual(data["metrics"]["seq_cells"], 4)
            self.assertEqual(data["metrics"]["comb_cells"], 10)
            self.assertIn("top", data["hierarchy"])
            self.assertIn("AND2_X1", data["details"]["gates"])

    def test_post_pnr_metrics_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            pnr_dir = Path(tmp) / "pnr"
            pnr_dir.mkdir()
            (pnr_dir / "cells.tsv").write_text(
                "instance\tmaster\tclass\tarea_um2\torigin\n"
                "core.alu._1_\tAND2_X1\tCORE\t1.064\tNETLIST\n"
                "core._2_\tDFF_X1\tCORE\t4.522\tNETLIST\n"
                "clkbuf_0\tCLKBUF_X3\tCORE\t2.128\tTIMING\n"
                "TAP_0\tWELLTAP_X1\tCORE_WELLTAP\t0.532\tSPECIAL\n"
                "FILL_0\tFILLCELL_X1\tCORE_SPACER\t0.266\tSPECIAL\n",
                encoding="utf-8",
            )
            (pnr_dir / "summary.json").write_text(
                json.dumps(
                    {
                        "clock_period_ns": 10.0,
                        "setup_wns_ns": 5.5,
                        "setup_tns_ns": 0.0,
                        "hold_wns_ns": 0.12,
                        "hold_tns_ns": 0.0,
                        "setup_violating_endpoints": 0,
                        "hold_violating_endpoints": 0,
                        "die_area_um2": 100.0,
                        "core_area_um2": 80.0,
                        "core_utilization_target_pct": 50,
                        "place_density": 0.65,
                        "parasitics": "global_routing",
                    }
                ),
                encoding="utf-8",
            )
            (pnr_dir / "power.rpt").write_text(
                "Group Internal Switching Leakage Total\n"
                "Macro 2.1e-03 0.0e+00 1.0e-05 2.11e-03 28.1%\n"
                "Total 5.0e-03 1.5e-03 1.0e-03 7.5e-03 100%\n",
                encoding="utf-8",
            )
            (pnr_dir / "clock_skew.rpt").write_text("  -0.025 setup skew\n", encoding="utf-8")
            (pnr_dir / "drv.rpt").write_text("max capacitance\n  net1 VIOLATED\n", encoding="utf-8")

            out_json = Path(tmp) / "metrics.json"
            timing_txt = Path(tmp) / "timing.txt"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "envs/hardening/scripts/parse_pnr_metrics.py"),
                    "--pnr-dir",
                    str(pnr_dir),
                    "--csv",
                    str(Path(tmp) / "util.csv"),
                    "--pretty",
                    str(Path(tmp) / "util.txt"),
                    "--gates",
                    str(Path(tmp) / "gates.txt"),
                    "--timing",
                    str(timing_txt),
                    "--metrics-json",
                    str(out_json),
                    "--isa",
                    "RV32I",
                ],
                check=True,
                capture_output=True,
            )
            data = um.load_metrics_json(out_json)
            self.assertEqual(data["flow"], "hardening")
            self.assertAlmostEqual(data["metrics"]["min_period_ns"], 4.5)
            self.assertAlmostEqual(data["metrics"]["fmax_mhz"], 1000.0 / 4.5, places=3)
            self.assertAlmostEqual(data["metrics"]["power_total_mw"], 7.5)
            self.assertAlmostEqual(data["metrics"]["power_macro_total_mw"], 2.11)
            timing_body = timing_txt.read_text(encoding="utf-8")
            self.assertIn("SRAM power", timing_body)
            self.assertEqual(data["metrics"]["drv_max_capacitance"], 1)
            self.assertIn("top.core.alu", data["hierarchy"])


class TestEcp5Emitter(unittest.TestCase):
    def test_ecp5_metrics_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "synth_stats.json").write_text(
                json.dumps(
                    {
                        "modules": {"\\top": {}, "\\utoss_riscv$top.core": {}},
                        "design": {"num_cells_by_type": {"LUT4": 500}},
                    }
                ),
                encoding="utf-8",
            )
            (tmp_path / "pnr_report.json").write_text(
                json.dumps(
                    {
                        "utilization": {
                            "TRELLIS_COMB": {"used": 5000, "available": 24288},
                            "TRELLIS_FF": {"used": 1800, "available": 24288},
                            "DP16KD": {"used": 4, "available": 56},
                        },
                        "fmax": {
                            "clk_i": {"achieved": 30.5, "constraint": 25.0},
                        },
                        "critical_paths": [
                            {
                                "path": [
                                    {"type": "logic", "delay": 10.0, "from": {"cell": "src_ff"}, "to": {"cell": "c1"}},
                                    {"type": "routing", "delay": 20.0, "from": {"cell": "c1"}, "to": {"cell": "dst_ff"}},
                                ]
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (tmp_path / "top_placed.json").write_text(
                json.dumps(
                    {
                        "modules": {
                            "top": {
                                "cells": {
                                    "core.c0": {"type": "TRELLIS_COMB"},
                                    "core.f0": {"type": "TRELLIS_FF"},
                                }
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            out_json = tmp_path / "metrics.json"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "envs/ecp5/trellis/scripts/parse_metrics.py"),
                    "--synth-stats",
                    str(tmp_path / "synth_stats.json"),
                    "--pnr-report",
                    str(tmp_path / "pnr_report.json"),
                    "--placed-json",
                    str(tmp_path / "top_placed.json"),
                    "--csv",
                    str(tmp_path / "util.csv"),
                    "--pretty",
                    str(tmp_path / "util.txt"),
                    "--summary",
                    str(tmp_path / "summary.txt"),
                    "--timing",
                    str(tmp_path / "timing.txt"),
                    "--metrics-json",
                    str(out_json),
                    "--isa",
                    "RV32I",
                    "--seed",
                    "3",
                ],
                check=True,
                capture_output=True,
            )
            data = um.load_metrics_json(out_json)
            self.assertEqual(data["flow"], "ecp5")
            self.assertEqual(data["config"]["seed"], 3)
            self.assertEqual(data["metrics"]["lut4"], 5000)
            self.assertEqual(data["metrics"]["ff"], 1800)
            self.assertAlmostEqual(data["metrics"]["fmax_mhz"], 30.5)
            self.assertTrue(data["metrics"]["timing_pass"])
            self.assertAlmostEqual(data["metrics"]["crit_path_total_ns"], 30.0)
            self.assertEqual(data["hierarchy"]["top.core"]["lut4"], 1)


class TestDe1SocEmitter(unittest.TestCase):
    def test_de1_soc_metrics_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "fit.summary").write_text(
                "Family : Cyclone V\n"
                "Device : 5CSEMA5F31C6\n"
                "Logic utilization (in ALMs) : 1,536 / 32,070 ( 5 % )\n"
                "Total registers : 1568\n"
                "Total pins : 15 / 457 ( 3 % )\n"
                "Total block memory bits : 32,768 / 4,065,280 ( < 1 % )\n"
                "Total RAM Blocks : 8 / 397 ( 2 % )\n"
                "Total DSP Blocks : 0 / 87 ( 0 % )\n",
                encoding="utf-8",
            )
            (tmp_path / "sta.summary").write_text(
                "Type  : Slow 1100mV 85C Model Setup 'CLOCK_50'\n"
                "Slack : 3.174\n"
                "TNS   : 0.000\n"
                "\n"
                "Type  : Slow 1100mV 85C Model Hold 'CLOCK_50'\n"
                "Slack : 0.376\n"
                "TNS   : 0.000\n",
                encoding="utf-8",
            )
            (tmp_path / "fitter.csv").write_text(
                "Compilation Hierarchy Node,ALMs needed [=A-B+C],Combinational ALUTs,Dedicated Logic Registers,"
                "Block Memory Bits,M10Ks,DSP Blocks,Full Hierarchy Name\n"
                "|top,1536.0 (0.5),1779 (1),1568 (0),32768,8,0,|top\n"
                "   |utoss_riscv:core|,1514.6 (596.0),1765 (684),1555 (465),0,0,0,|top|utoss_riscv:core\n"
                "      |ALU:alu|,343.9 (343.9),478 (478),0 (0),0,0,0,|top|utoss_riscv:core|ALU:alu\n",
                encoding="utf-8",
            )
            out_json = tmp_path / "metrics.json"
            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "envs/de1-soc/quartus/scripts/parse_metrics.py"),
                    "--fit-summary",
                    str(tmp_path / "fit.summary"),
                    "--sta-summary",
                    str(tmp_path / "sta.summary"),
                    "--fitter-csv",
                    str(tmp_path / "fitter.csv"),
                    "--sdc",
                    str(REPO_ROOT / "envs/de1-soc/quartus/utoss-risc-v.sdc"),
                    "--metrics-json",
                    str(out_json),
                    "--isa",
                    "RV32I",
                    "--seed",
                    "2",
                ],
                check=True,
                capture_output=True,
            )
            data = um.load_metrics_json(out_json)
            self.assertEqual(data["flow"], "de1-soc")
            self.assertEqual(data["config"]["seed"], 2)
            self.assertEqual(data["metrics"]["alms"], 1536)
            self.assertEqual(data["metrics"]["alms_avail"], 32070)
            self.assertEqual(data["metrics"]["registers"], 1568)
            self.assertEqual(data["metrics"]["primary_clock"], "CLOCK_50")
            self.assertAlmostEqual(data["metrics"]["clock_period_ns"], 20.0)
            self.assertAlmostEqual(data["metrics"]["min_period_ns"], 20.0 - 3.174, places=3)
            self.assertAlmostEqual(data["metrics"]["fmax_mhz"], 1000.0 / (20.0 - 3.174), places=3)
            self.assertIn("top.core.alu", data["hierarchy"])
            self.assertAlmostEqual(data["hierarchy"]["top.core.alu"]["alms"], 343.9)


class TestEmbenchEmitter(unittest.TestCase):
    def test_embench_metrics_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            mock_sim = tmp_path / "mock_sim.sh"
            mock_sim.write_text(
                "#!/bin/sh\n"
                "bench=''\n"
                "for arg in \"$@\"; do\n"
                "  case \"$arg\" in +BENCH=*) bench=${arg#+BENCH=} ;; esac\n"
                "done\n"
                "echo \"EMBENCH_RESULT bench=$bench status=PASS cycles=1500 instret=1000 cpi=1.5000 ipc=0.6667 stall_cycles=150 flush_cycles=300 exit_code=0\"\n",
                encoding="utf-8",
            )
            mock_sim.chmod(mock_sim.stat().st_mode | stat.S_IXUSR)

            out_dir = tmp_path / "out"
            (out_dir / "mem").mkdir(parents=True)
            (out_dir / "elf").mkdir(parents=True)
            metrics_out = out_dir / "metrics.json"
            results_out = out_dir / "results.json"

            subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "benchmarks/embench/run_embench.py"),
                    "--sim",
                    str(mock_sim),
                    "--out-dir",
                    str(out_dir),
                    "--isa",
                    "RV32I/rv32i",
                    "--size-tool",
                    "true",
                    "--json-out",
                    str(results_out),
                    "--metrics-out",
                    str(metrics_out),
                    "crc32",
                    "ud",
                ],
                check=True,
                capture_output=True,
            )
            data = um.load_metrics_json(metrics_out)
            self.assertEqual(data["flow"], "embench")
            self.assertEqual(data["metrics"]["passed"], 2)
            self.assertEqual(data["metrics"]["total"], 2)
            self.assertTrue(data["metrics"]["all_passed"])
            self.assertAlmostEqual(data["metrics"]["cpi"], 1.5)
            self.assertAlmostEqual(data["metrics"]["stall_pct"], 10.0)
            self.assertAlmostEqual(data["metrics"]["flush_pct"], 20.0)
            self.assertEqual(len(data["details"]["benchmarks"]), 2)
            # Legacy results.json still written and valid
            legacy = json.loads(results_out.read_text(encoding="utf-8"))
            self.assertAlmostEqual(legacy["geomean_cpi"], 1.5)
            self.assertAlmostEqual(legacy["flush_pct"], 20.0)


class TestReadmeMetricsUpdater(unittest.TestCase):
    def test_aggregate_multi_seed_and_update_readme(self):
        import update_readme_metrics as urm

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            arts = tmp_path / "metrics-artifacts"

            # Bundled 2-seed DE1-SoC artifact + a per-seed artifact that must be ignored
            for seed, alms, fmax in ((1, 1500, 60.0), (2, 1600, 58.0)):
                um.write_metrics_json(
                    arts / "de1-soc-quartus-reports-RV32I" / f"seed-{seed}" / "metrics" / "metrics.json",
                    um.build_metrics_payload(
                        flow="de1-soc",
                        config={"isa": "RV32I", "device": "5CSEMA5F31C6", "seed": seed},
                        metrics={"alms": alms, "registers": 1568, "fmax_mhz": fmax},
                    ),
                )
            um.write_metrics_json(
                arts / "de1-soc-quartus-reports-RV32I-seed-1" / "metrics" / "metrics.json",
                um.build_metrics_payload(
                    flow="de1-soc",
                    config={"isa": "RV32I", "device": "5CSEMA5F31C6", "seed": 1},
                    metrics={"alms": 9999, "registers": 9999, "fmax_mhz": 1.0},
                ),
            )

            # Bundled 2-seed ECP5 artifact
            for seed, lut4, fmax in ((1, 5300, 30.0), (2, 5400, 31.0)):
                um.write_metrics_json(
                    arts / "ecp5-reports-RV32I" / f"seed-{seed}" / "metrics.json",
                    um.build_metrics_payload(
                        flow="ecp5",
                        config={"isa": "RV32I", "device": "LFE5U-25F-7BG256I", "seed": seed},
                        metrics={"lut4": lut4, "ff": 1800, "fmax_mhz": fmax},
                    ),
                )

            # Hardening post-PnR + pre-PnR (pre-PnR must be ignored)
            um.write_metrics_json(
                arts / "hardening-reports-RV32I" / "metrics" / "metrics.json",
                um.build_metrics_payload(
                    flow="hardening",
                    config={"isa": "RV32I", "pdk": "nangate45"},
                    metrics={
                        "std_cell_area_um2": 69685.0,
                        "fmax_mhz": 212.8,
                        "power_total_mw": 8.52,
                        "clock_period_ns": 10.0,
                    },
                ),
            )
            um.write_metrics_json(
                arts / "hardening-reports-RV32I" / "metrics" / "synth_metrics.json",
                um.build_metrics_payload(
                    flow="hardening_pre_pnr",
                    config={"isa": "RV32I", "pdk": "nangate45"},
                    metrics={"total_cells": 100, "total_area_um2": 100.0},
                ),
            )

            # Benchmarks (CoreMark + Embench)
            um.write_metrics_json(
                arts / "benchmark-reports-RV32I" / "coremark_metrics.json",
                um.build_metrics_payload(
                    flow="coremark",
                    config={"isa": "RV32I/rv32i", "iterations": 1},
                    metrics={"cpi": 1.6524, "ipc": 0.6052, "coremark_per_mhz": 0.84},
                ),
            )
            um.write_metrics_json(
                arts / "benchmark-reports-RV32I" / "embench_metrics.json",
                um.build_metrics_payload(
                    flow="embench",
                    config={"isa": "RV32I/rv32i"},
                    metrics={"passed": 19, "total": 19, "geomean_cpi": 1.4504, "geomean_ipc": 0.6895},
                ),
            )

            # Additional configs to verify ordering (RV32I, RV32IZicsr, RV32IZicond)
            um.write_metrics_json(
                arts / "hardening-reports-RV32IZicsr" / "metrics" / "metrics.json",
                um.build_metrics_payload(
                    flow="hardening",
                    config={"isa": "RV32IZicsr", "pdk": "nangate45"},
                    metrics={"std_cell_area_um2": 72000.0, "fmax_mhz": 210.0, "power_total_mw": 8.9},
                ),
            )
            um.write_metrics_json(
                arts / "hardening-reports-RV32IZicond" / "metrics" / "metrics.json",
                um.build_metrics_payload(
                    flow="hardening",
                    config={"isa": "RV32IZicond", "pdk": "nangate45"},
                    metrics={"std_cell_area_um2": 70500.0, "fmax_mhz": 211.5, "power_total_mw": 8.6},
                ),
            )
            um.write_metrics_json(
                arts / "benchmark-reports-RV32IZicond" / "coremark_metrics.json",
                um.build_metrics_payload(
                    flow="coremark",
                    config={"isa": "RV32IZicond/rv32i_zicond", "iterations": 1},
                    metrics={"cpi": 1.6100, "ipc": 0.6211, "coremark_per_mhz": 0.87},
                ),
            )

            readme = tmp_path / "README.md"
            readme.write_text(
                f"# Title\n\n{urm.START_MARKER}\nold\n{urm.END_MARKER}\n\n## Footer\n",
                encoding="utf-8",
            )
            summary_path = tmp_path / "docs" / "metrics.json"

            rc = urm.main(
                [
                    "--artifacts-dir",
                    str(arts),
                    "--summary-json",
                    str(summary_path),
                    "--readme",
                    str(readme),
                ]
            )
            self.assertEqual(rc, 0)

            summary = json.loads(summary_path.read_text(encoding="utf-8"))
            self.assertEqual(list(summary["configs"].keys()), ["RV32I", "RV32IZicsr", "RV32IZicond"])
            rv32i = summary["configs"]["RV32I"]
            self.assertEqual(rv32i["de1-soc"]["seeds"], 2)
            self.assertAlmostEqual(rv32i["de1-soc"]["alms"], 1550.0)
            self.assertAlmostEqual(rv32i["de1-soc"]["fmax_mhz"], 59.0)
            self.assertEqual(rv32i["ecp5"]["seeds"], 2)
            self.assertAlmostEqual(rv32i["ecp5"]["lut4"], 5350.0)
            self.assertAlmostEqual(rv32i["ecp5"]["fmax_mhz"], 30.5)
            self.assertAlmostEqual(summary["configs"]["RV32IZicond"]["coremark"]["coremark_per_mhz"], 0.87)

            rendered = readme.read_text(encoding="utf-8")
            self.assertIn('<th colspan="3" align="center">Benchmarks</th>', rendered)
            self.assertIn('<th colspan="3" align="center">Nangate45</th>', rendered)
            self.assertIn('<th colspan="2" align="center">ECP5</th>', rendered)
            self.assertIn('<th colspan="2" align="center">DE1-SoC</th>', rendered)
            self.assertIn('<td align="left"><code>RV32I</code></td>', rendered)
            self.assertIn('<td align="left"><code>RV32IZicond</code></td>', rendered)
            self.assertIn('<td align="right">0.605</td>', rendered)
            self.assertIn('<td align="right">0.84</td>', rendered)
            self.assertIn('<td align="right">0.690</td>', rendered)
            self.assertIn('<td align="right">69,685</td>', rendered)
            self.assertIn('<td align="right">212.8</td>', rendered)
            self.assertIn('<td align="right">8.52</td>', rendered)
            self.assertIn('<td align="right">5,350</td>', rendered)
            self.assertIn('<td align="right">30.5</td>', rendered)
            self.assertIn('<td align="right">1,550</td>', rendered)
            self.assertIn('<td align="right">59.0</td>', rendered)
            self.assertIn("ECP5: 2-seed mean", rendered)
            self.assertIn("DE1-SoC: 2-seed mean", rendered)
            self.assertIn("### Placement", rendered)
            self.assertIn('src="envs/hardening/images/RV32I/modules_clean.png"', rendered)
            self.assertIn('src="envs/ecp5/trellis/images/RV32I/placement_clean.png"', rendered)
            self.assertIn('src="envs/de1-soc/quartus/images/RV32I/placement_clean.png"', rendered)
            self.assertIn('src="envs/hardening/images/RV32IZicond/modules_clean.png"', rendered)
            self.assertIn('src="envs/ecp5/trellis/images/RV32IZicond/placement_clean.png"', rendered)
            self.assertIn('src="envs/de1-soc/quartus/images/RV32IZicond/placement_clean.png"', rendered)
            self.assertIn('src="docs/images/legend_nangate45.png"', rendered)
            self.assertIn('src="docs/images/legend_ecp5.png"', rendered)
            self.assertIn('src="docs/images/legend_de1_soc.png"', rendered)
            self.assertIn("## Footer", rendered)

            # `--from-summary --check` should pass cleanly when README matches
            rc_check = urm.main(["--from-summary", str(summary_path), "--readme", str(readme), "--check"])
            self.assertEqual(rc_check, 0)

            # Re-running with the same CI artifacts must be a byte-for-byte no-op (no diff)
            summary_before = summary_path.read_text(encoding="utf-8")
            readme_before = readme.read_text(encoding="utf-8")
            rc_repeat = urm.main(
                [
                    "--artifacts-dir",
                    str(arts),
                    "--summary-json",
                    str(summary_path),
                    "--readme",
                    str(readme),
                ]
            )
            self.assertEqual(rc_repeat, 0)
            self.assertEqual(summary_path.read_text(encoding="utf-8"), summary_before)
            self.assertEqual(readme.read_text(encoding="utf-8"), readme_before)

    def test_merge_subset_preserves_untouched_entries(self):
        import update_readme_metrics as urm

        base = {
            "schema_version": 1,
            "configs": {
                "RV32I": {"hardening": {"std_cell_area_um2": 70000.0}, "ecp5": {"seeds": 10, "lut4": 5350.0}},
                "RV32IZicsr": {"hardening": {"std_cell_area_um2": 72000.0}},
            },
        }
        updates = {
            "schema_version": 1,
            "configs": {
                "RV32I": {"hardening": {"std_cell_area_um2": 69000.0}},
            },
        }
        merged = urm._merge_summaries(base, updates)
        self.assertEqual(merged["configs"]["RV32I"]["hardening"]["std_cell_area_um2"], 69000.0)
        self.assertEqual(merged["configs"]["RV32I"]["ecp5"]["lut4"], 5350.0)
        self.assertEqual(merged["configs"]["RV32IZicsr"]["hardening"]["std_cell_area_um2"], 72000.0)


if __name__ == "__main__":
    unittest.main()
