#!/usr/bin/env python3
"""Unit tests for scripts/metrics/metrics_diff.py, svg_table.py, and post_comment.js."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

import metrics_diff as md
import svg_table


FIT_SUMMARY_BASE = """\
Fitter Status : Successful - Sat Nov 21 16:22:02 2026
Quartus Prime Version : 25.1std.0 Build 1129 10/21/2025 SC Lite Edition
Revision Name : utoss-risc-v
Top-level Entity Name : top
Family : Cyclone V
Device : 5CSEMA5F31C6
Timing Models : Final
Logic utilization (in ALMs) : 2,160 / 32,070 ( 7 % )
Total registers : 1575
Total pins : 15 / 457 ( 3 % )
Total virtual pins : 0
Total block memory bits : 32,768 / 4,065,280 ( < 1 % )
Total RAM Blocks : 8 / 397 ( 2 % )
Total DSP Blocks : 0 / 87 ( 0 % )
"""

FIT_SUMMARY_PR = """\
Fitter Status : Successful - Sat Nov 28 05:00:00 2026
Quartus Prime Version : 25.1std.0 Build 1129 10/21/2025 SC Lite Edition
Revision Name : utoss-risc-v
Top-level Entity Name : top
Family : Cyclone V
Device : 5CSEMA5F31C6
Timing Models : Final
Logic utilization (in ALMs) : 2,100 / 32,070 ( 7 % )
Total registers : 1600
Total pins : 15 / 457 ( 3 % )
Total virtual pins : 0
Total block memory bits : 32,768 / 4,065,280 ( < 1 % )
Total RAM Blocks : 8 / 397 ( 2 % )
Total DSP Blocks : 2 / 87 ( 2 % )
"""

STA_SUMMARY_BASE = """\
------------------------------------------------------------
Timing Analyzer Summary
------------------------------------------------------------

Type  : Slow 1100mV 85C Model Setup 'CLOCK_50'
Slack : 2.010
TNS   : 0.000

Type  : Slow 1100mV 85C Model Hold 'CLOCK_50'
Slack : 0.376
TNS   : 0.000

Type  : Fast 1100mV 0C Model Setup 'CLOCK_50'
Slack : 10.064
TNS   : -1.000

------------------------------------------------------------
"""

STA_SUMMARY_PR = """\
------------------------------------------------------------
Timing Analyzer Summary
------------------------------------------------------------

Type  : Slow 1100mV 85C Model Setup 'CLOCK_50'
Slack : 2.510
TNS   : 0.000

Type  : Slow 1100mV 85C Model Hold 'CLOCK_50'
Slack : 0.376
TNS   : 0.000

Type  : Fast 1100mV 0C Model Setup 'CLOCK_50'
Slack : 9.064
TNS   : -0.500

------------------------------------------------------------
"""

FITTER_CSV_BASE = """\
Compilation Hierarchy Node,ALMs needed [=A-B+C],[A] ALMs used in final placement,[B] Estimate of ALMs recoverable by dense packing,[C] Estimate of ALMs unavailable,ALMs used for memory,Combinational ALUTs,Dedicated Logic Registers,I/O Registers,Block Memory Bits,M10Ks,DSP Blocks,Pins,Virtual Pins,Full Hierarchy Name,Entity Name,Library Name
|top,1525.5 (0.5),1660.0 (0.5),159.5 (0.0),25.0 (0.0),0.0 (0.0),1779 (1),1568 (0),0 (0),32768,8,0,15,0,|top,top,work
   |utoss_riscv:core|,1514.6 (596.0),1645.7 (610.8),155.9 (23.1),24.9 (8.3),0.0 (0.0),1765 (684),1555 (465),0 (0),0,0,0,0,0,|top|utoss_riscv:core,utoss_riscv,work
      |ALU:alu|,343.9 (343.9),345.8 (345.8),14.7 (14.7),12.7 (12.7),0.0 (0.0),478 (478),0 (0),0 (0),0,0,0,0,0,|top|utoss_riscv:core|ALU:alu,ALU,work
"""

FITTER_CSV_PR = """\
Compilation Hierarchy Node,ALMs needed [=A-B+C],[A] ALMs used in final placement,[B] Estimate of ALMs recoverable by dense packing,[C] Estimate of ALMs unavailable,ALMs used for memory,Combinational ALUTs,Dedicated Logic Registers,I/O Registers,Block Memory Bits,M10Ks,DSP Blocks,Pins,Virtual Pins,Full Hierarchy Name,Entity Name,Library Name
|top,1500.0 (0.5),1640.0 (0.5),165.0 (0.0),25.0 (0.0),0.0 (0.0),1750 (1),1568 (0),0 (0),32768,8,0,15,0,|top,top,work
   |utoss_riscv:core|,1514.6 (596.0),1645.7 (610.8),155.9 (23.1),24.9 (8.3),0.0 (0.0),1765 (684),1555 (465),0 (0),0,0,0,0,0,|top|utoss_riscv:core,utoss_riscv,work
      |ALU:alu|,343.9 (343.9),345.8 (345.8),14.7 (14.7),12.7 (12.7),0.0 (0.0),478 (478),0 (0),0 (0),0,0,0,0,0,|top|utoss_riscv:core|ALU:alu,ALU,work
"""

SYNTH_UTIL_BASE = """\
Hierarchy Node,Total Cells,Total Area (um^2),Combinational Cells,Combinational Area (um^2),Sequential Cells,Sequential Area (um^2)
top,30931,58389.93,25077,31918.14,5854,26471.79
ALU$top.core.u_execute_stage.alu,1040,1171.46,1040,1171.46,0,0.00
"""

SYNTH_UTIL_PR = """\
Hierarchy Node,Total Cells,Total Area (um^2),Combinational Cells,Combinational Area (um^2),Sequential Cells,Sequential Area (um^2)
top,30831,58189.93,24977,31718.14,5854,26471.79
ALU$top.core.u_execute_stage.alu,1040,1171.46,1040,1171.46,0,0.00
"""

PNR_GATES_BASE = """\
====================================================================
            OPENROAD POST-PNR GATE BREAKDOWN (Nangate45)
====================================================================
Cell Type        |      Count |  Total Area (um^2) |   % Area
--------------------------------------------------------------------
DFF_X1           |       5334 |           24120.35 |   32.74%
BUF_X16          |        295 |            1961.75 |    2.66%
OLD_ONLY_X1      |         10 |              20.00 |    0.03%
--------------------------------------------------------------------
TOTAL (logic)    |       5639 |           26102.10 |  100.00%
====================================================================

Inserted by OpenROAD         |      Count |        Area (um^2)
--------------------------------------------------------------------
CTS buffers                  |       1683 |            1818.64
hold buffers                 |          0 |               0.00
filler cells                 |      50254 |           42351.19
====================================================================
"""

PNR_GATES_PR = """\
====================================================================
            OPENROAD POST-PNR GATE BREAKDOWN (Nangate45)
====================================================================
Cell Type        |      Count |  Total Area (um^2) |   % Area
--------------------------------------------------------------------
DFF_X1           |       5334 |           24120.35 |   32.80%
BUF_X16          |        250 |            1662.50 |    2.26%
NEW_ONLY_X1      |          5 |              15.00 |    0.02%
--------------------------------------------------------------------
TOTAL (logic)    |       5589 |           25797.85 |  100.00%
====================================================================

Inserted by OpenROAD         |      Count |        Area (um^2)
--------------------------------------------------------------------
CTS buffers                  |       1600 |            1720.00
hold buffers                 |          0 |               0.00
filler cells                 |      50400 |           42500.00
====================================================================
"""

PNR_TIMING_BASE = """\
====================================================================
          OPENROAD/OPENSTA POST-PNR TIMING SUMMARY (Nangate45)
====================================================================
Parasitics                       : global_routing

-- Timing ----------------------------------------------------------
Clock period (clk)               :    10.000 ns
Setup WNS                        :     5.670 ns
Setup TNS                        :     0.000 ns
Setup violating endpoints        :         0
Hold WNS                         :     0.093 ns
Hold TNS                         :     0.000 ns
Hold violating endpoints         :         0
Min. period (period - setup WNS) :     4.330 ns
Est. Fmax                        :    230.93 MHz
Clock skew (setup)               :    -0.050 ns

-- Design rule violations ------------------------------------------
Max slew violations              :         0
Max capacitance violations       :         0
Max fanout violations            :         0

-- Area ------------------------------------------------------------
Die area                         :    119529.23 um^2
Core area                        :    116219.12 um^2
Std cell area (logic + taps)     :     73867.93 um^2
Core utilization                 :       63.56 %
  (floorplan target 50%, placement density 0.65)

-- Power (typical corner, 10% input activity) ----------------------
Internal                         :       5.6280 mW
Switching                        :       1.9039 mW
Leakage                          :       1.6495 mW
Total                            :       9.1814 mW
====================================================================
"""

PNR_TIMING_PR = """\
====================================================================
          OPENROAD/OPENSTA POST-PNR TIMING SUMMARY (Nangate45)
====================================================================
Parasitics                       : global_routing

-- Timing ----------------------------------------------------------
Clock period (clk)               :    10.000 ns
Setup WNS                        :     6.000 ns
Setup TNS                        :     0.000 ns
Setup violating endpoints        :         0
Hold WNS                         :     0.093 ns
Hold TNS                         :     0.000 ns
Hold violating endpoints         :         0
Min. period (period - setup WNS) :     4.000 ns
Est. Fmax                        :    250.00 MHz
Clock skew (setup)               :    -0.020 ns

-- Design rule violations ------------------------------------------
Max slew violations              :         0
Max capacitance violations       :         0
Max fanout violations            :         0

-- Area ------------------------------------------------------------
Die area                         :    119529.23 um^2
Core area                        :    116219.12 um^2
Std cell area (logic + taps)     :     74000.00 um^2
Core utilization                 :       63.67 %
  (floorplan target 50%, placement density 0.65)

-- Power (typical corner, 10% input activity) ----------------------
Internal                         :       5.5000 mW
Switching                        :       1.9039 mW
Leakage                          :       1.6495 mW
Total                            :       9.0534 mW
====================================================================
"""


SVG_NS = "{http://www.w3.org/2000/svg}"


def parse_svg_file(path):
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read()
    root = ET.fromstring(raw)
    return raw, root


def svg_all_text(root):
    """Collect full text of every <text> element (including <tspan> children)."""
    return ["".join(el.itertext()) for el in root.iter(f"{SVG_NS}text")]


def svg_triangles(root):
    """Return list of (sentiment, direction) for every polygon/circle indicator."""
    out = []
    for tag in ("polygon", "circle"):
        for el in root.iter(f"{SVG_NS}{tag}"):
            s = el.attrib.get("data-sentiment")
            d = el.attrib.get("data-direction")
            if s and d:
                out.append((s, d))
    return out


class TestMetricsDiff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="test-metrics-diff-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, relpath, content):
        path = os.path.join(self.tmp, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_fit_summary_svg_triangles_two_line_cells_and_full_report(self):
        b = self._write("base.fit.summary", FIT_SUMMARY_BASE)
        p = self._write("pr.fit.summary", FIT_SUMMARY_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_fit_summary(b, p, svg_dir=svg_dir)

        self.assertIn('<picture>', out)
        self.assertIn('media="(prefers-color-scheme: dark)" srcset="fitter_summary-dark.svg"', out)
        self.assertIn('media="(prefers-color-scheme: light)" srcset="fitter_summary-light.svg"', out)
        self.assertIn('src="fitter_summary-light.svg"', out)
        self.assertIn("<summary>Full report: Fitter Summary</summary>", out)
        self.assertIn("Fitter Status : Successful - Sat Nov 28", out)

        raw_l, root = parse_svg_file(os.path.join(svg_dir, "fitter_summary-light.svg"))
        raw_d, root_d = parse_svg_file(os.path.join(svg_dir, "fitter_summary-dark.svg"))
        self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
        self.assertEqual(int(root_d.attrib["width"]), svg_table.BASE_WIDTH)
        self.assertEqual(root.attrib["data-theme"], "light")
        self.assertEqual(root_d.attrib["data-theme"], "dark")
        self.assertIn("--bg: #ffffff;", raw_l)
        self.assertIn("--bg: #0d1117;", raw_d)
        self.assertIn("Roboto Mono", raw_l)
        self.assertIn("Roboto Mono", raw_d)

        texts = svg_all_text(root)
        # Metadata timestamp skipped; unchanged metrics omitted
        self.assertNotIn("Fitter Status", texts)
        self.assertNotIn("Total pins", texts)
        self.assertNotIn("Total RAM Blocks", texts)
        # Line 1: old -> new ; Line 2: delta, %diff
        self.assertIn("2,160 \u2192 2,100", texts)
        self.assertIn("-60, -2.78%", texts)
        self.assertIn("1,575 \u2192 1,600", texts)
        self.assertIn("+25, +1.59%", texts)
        self.assertIn("0 \u2192 2", texts)
        self.assertIn("+2, N/A", texts)

        # ALMs down = good/down; Registers up = bad/up; DSPs up = bad/up
        self.assertEqual(
            svg_triangles(root),
            [("good", "down"), ("bad", "up"), ("bad", "up")],
        )

    def test_fit_summary_unchanged_reports_no_changes_without_svg(self):
        b = self._write("base.fit.summary", FIT_SUMMARY_BASE)
        p = self._write("pr.fit.summary", FIT_SUMMARY_BASE)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_fit_summary(b, p, svg_dir=svg_dir)
        self.assertIn("*No changes detected*", out)
        self.assertIn("<details>", out)
        self.assertFalse(os.path.exists(os.path.join(svg_dir, "fitter_summary-light.svg")))
        self.assertFalse(os.path.exists(os.path.join(svg_dir, "fitter_summary-dark.svg")))

    def test_sta_summary_direction_and_negative_tns(self):
        b = self._write("base.sta.summary", STA_SUMMARY_BASE)
        p = self._write("pr.sta.summary", STA_SUMMARY_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_sta_summary(b, p, svg_dir=svg_dir)

        table_part, details_part = out.split("<!-- FULL_REPORT_START -->", 1)
        self.assertIn('src="timing_summary-light.svg"', table_part)
        self.assertIn('srcset="timing_summary-dark.svg"', table_part)
        self.assertIn("Slow 1100mV 85C Model Hold", details_part)

        _, root = parse_svg_file(os.path.join(svg_dir, "timing_summary-light.svg"))
        self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
        texts = svg_all_text(root)
        # Setup slack increased -> good/up; Hold omitted; Fast setup slack dropped -> bad/down; TNS improved -> good/up
        self.assertIn("Slow 1100mV 85C Model Setup 'CLOCK_50'", texts)
        self.assertNotIn("Slow 1100mV 85C Model Hold 'CLOCK_50'", texts)
        self.assertIn("2.010 \u2192 2.510", texts)
        self.assertIn("+0.500, +24.88%", texts)
        self.assertIn("10.064 \u2192 9.064", texts)
        self.assertIn("-1.000, -9.94%", texts)
        self.assertIn("-1.000 \u2192 -0.500", texts)
        self.assertIn("+0.500, +50.00%", texts)
        self.assertEqual(
            svg_triangles(root),
            [("good", "up"), ("bad", "down"), ("good", "up")],
        )

    def test_fitter_utilization_drops_unchanged_columns_and_matches_base_width(self):
        b = self._write("base.csv", FITTER_CSV_BASE)
        p = self._write("pr.csv", FITTER_CSV_PR)
        pretty = self._write("pr.pretty.txt", "PRETTY CONTENT\n")
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_fitter_by_entity(b, p, pretty, svg_dir=svg_dir)

        self.assertIn("PRETTY CONTENT", out)
        raw, root = parse_svg_file(os.path.join(svg_dir, "fitter_by_entity-light.svg"))
        # Matches BASE_WIDTH exactly with identical font size (never shrunk on GitHub)
        self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
        self.assertIn(f"font-size: {svg_table.FONT_PRIMARY:g}px;", raw)

        # Only changed columns appear; unchanged columns are omitted
        hdrs = [
            el.attrib["data-header"]
            for el in root.iter(f"{SVG_NS}g")
            if "data-header" in el.attrib
        ]
        for col in ("ALMs Needed", "[A] ALMs Used", "[B] ALMs Recoverable", "Comb ALUTs"):
            self.assertIn(col, hdrs)
        for unchanged_col in ("M10Ks", "DSPs", "Pins", "Virtual Pins", "I/O Regs"):
            self.assertNotIn(unchanged_col, hdrs)

        texts = svg_all_text(root)
        # Unchanged child rows omitted
        self.assertNotIn("utoss_riscv:core", " ".join(texts))
        # ALMs needed down -> good/down; [A] down -> good/down; [B] Recoverable up -> good/up; Comb ALUTs down -> good/down
        self.assertIn("1,525.5 \u2192 1,500.0", texts)
        self.assertIn("-25.5, -1.67%", texts)
        self.assertIn("159.5 \u2192 165.0", texts)
        self.assertIn("+5.5, +3.45%", texts)
        self.assertEqual(
            svg_triangles(root),
            [("good", "down"), ("good", "down"), ("good", "up"), ("good", "down")],
        )

    def test_utilization_csv_omits_unchanged_rows_and_preserves_dollar_names(self):
        b = self._write("base.csv", SYNTH_UTIL_BASE)
        p = self._write("pr.csv", SYNTH_UTIL_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_utilization_csv(
            b,
            p,
            None,
            title="Hardening Utilization",
            key_header="Hierarchy / Module",
            svg_dir=svg_dir,
            svg_stem="hardening_utilization",
        )
        table_part, details_part = out.split("<!-- FULL_REPORT_START -->", 1)
        self.assertIn('src="hardening_utilization-light.svg"', table_part)
        self.assertIn("ALU$top", details_part)

        _, root = parse_svg_file(os.path.join(svg_dir, "hardening_utilization-light.svg"))
        self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
        texts = svg_all_text(root)
        self.assertIn("top", texts)
        self.assertIn("30,931 \u2192 30,831", texts)
        self.assertIn("-100, -0.32%", texts)
        # Unchanged ALU row omitted from SVG
        self.assertNotIn("ALU$top.core.u_execute_stage.alu", texts)
        # 4 changed columns (Total Cells/Area, Comb Cells/Area), 2 unchanged blank
        self.assertEqual(len(svg_triangles(root)), 4)

    def test_pnr_gate_breakdown_both_tables_added_removed_and_filler_neutral(self):
        b = self._write("base_gates.txt", PNR_GATES_BASE)
        p = self._write("pr_gates.txt", PNR_GATES_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_gate_breakdown(
            b, p, title="Post-PnR Gate Breakdown", svg_dir=svg_dir, svg_stem="pnr_gate_breakdown"
        )
        self.assertIn('src="pnr_gate_breakdown-light.svg"', out)
        self.assertIn('src="pnr_gate_breakdown_inserted-light.svg"', out)

        raw_g, root_g = parse_svg_file(os.path.join(svg_dir, "pnr_gate_breakdown-light.svg"))
        texts_g = svg_all_text(root_g)
        self.assertEqual(int(root_g.attrib["width"]), svg_table.BASE_WIDTH)
        # DFF_X1: only % Area changed (neutral up)
        self.assertIn("DFF_X1", texts_g)
        self.assertIn("32.74 \u2192 32.80", texts_g)
        self.assertIn("+0.06, +0.18%", texts_g)
        # Added cell has NEW badge and "+5, new"
        self.assertIn("NEW_ONLY_X1", texts_g)
        self.assertIn("NEW", texts_g)
        self.assertIn("+5, new", texts_g)
        # Removed cell has strikethrough class
        self.assertIn("OLD_ONLY_X1", texts_g)
        self.assertIn('class="cell-primary cell-removed"', raw_g)
        # TOTAL (logic) pinned at bottom
        self.assertIn("TOTAL (logic)", texts_g)
        self.assertGreater(texts_g.index("TOTAL (logic)"), texts_g.index("OLD_ONLY_X1"))

        _, root_i = parse_svg_file(os.path.join(svg_dir, "pnr_gate_breakdown_inserted-light.svg"))
        texts_i = svg_all_text(root_i)
        self.assertEqual(int(root_i.attrib["width"]), svg_table.BASE_WIDTH)
        self.assertIn("CTS buffers", texts_i)
        self.assertIn("filler cells", texts_i)
        self.assertNotIn("hold buffers", texts_i)
        # CTS buffers down (2x good/down), filler cells up (2x neutral/up)
        self.assertEqual(
            svg_triangles(root_i),
            [("good", "down"), ("good", "down"), ("neutral", "up"), ("neutral", "up")],
        )

    def test_pnr_timing_directions_and_clock_skew_abs(self):
        b = self._write("base_timing.txt", PNR_TIMING_BASE)
        p = self._write("pr_timing.txt", PNR_TIMING_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_pnr_timing(b, p, svg_dir=svg_dir)

        table_part, details_part = out.split("<!-- FULL_REPORT_START -->", 1)
        self.assertIn('src="pnr_timing-light.svg"', table_part)
        self.assertIn("Clock period (clk)", details_part)

        _, root = parse_svg_file(os.path.join(svg_dir, "pnr_timing-light.svg"))
        self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
        texts = svg_all_text(root)
        self.assertIn("Setup WNS (ns)", texts)
        self.assertIn("5.670 \u2192 6.000", texts)
        self.assertIn("+0.330, +5.82%", texts)
        self.assertIn("Clock skew (setup) (ns)", texts)
        self.assertIn("-0.050 \u2192 -0.020", texts)
        self.assertIn("+0.030, +60.00%", texts)
        self.assertIn("Std cell area (logic + taps) (um^2)", texts)
        self.assertIn("Core utilization (%)", texts)
        self.assertNotIn("Clock period (clk) (ns)", texts)
        self.assertNotIn("Die area (um^2)", texts)
        # Setup WNS good/up, Min. period good/down, Est. Fmax good/up,
        # Clock skew (-0.050 -> -0.020) good/up, Std cell area bad/up,
        # Core utilization neutral/up, Internal good/down, Total good/down
        self.assertEqual(
            svg_triangles(root),
            [
                ("good", "up"),
                ("good", "down"),
                ("good", "up"),
                ("good", "up"),
                ("bad", "up"),
                ("neutral", "up"),
                ("good", "down"),
                ("good", "down"),
            ],
        )

    def test_missing_baseline_shows_message_and_full_report(self):
        p = self._write("pr.fit.summary", FIT_SUMMARY_PR)
        svg_dir = os.path.join(self.tmp, "svgs")
        out = md.diff_fit_summary(None, p, svg_dir=svg_dir)
        self.assertIn("*No baseline available*", out)
        self.assertIn("<summary>Full report: Fitter Summary</summary>", out)
        self.assertFalse(os.path.exists(os.path.join(svg_dir, "fitter_summary-light.svg")))
        self.assertFalse(os.path.exists(os.path.join(svg_dir, "fitter_summary-dark.svg")))

    def test_cli_end_to_end_aggregate_and_uniform_fonts_and_legend(self):
        base_de1 = os.path.join(self.tmp, "base_de1")
        pr_de1 = os.path.join(self.tmp, "pr_de1")
        self._write("base_de1/output_files/utoss-risc-v.fit.summary", FIT_SUMMARY_BASE)
        self._write("pr_de1/output_files/utoss-risc-v.fit.summary", FIT_SUMMARY_PR)
        self._write("base_de1/output_files/utoss-risc-v.sta.summary", STA_SUMMARY_BASE)
        self._write("pr_de1/output_files/utoss-risc-v.sta.summary", STA_SUMMARY_PR)
        self._write("base_de1/metrics/fitter_utilization.csv", FITTER_CSV_BASE)
        self._write("pr_de1/metrics/fitter_utilization.csv", FITTER_CSV_PR)

        base_h = os.path.join(self.tmp, "base_h")
        pr_h = os.path.join(self.tmp, "pr_h")
        self._write("base_h/metrics/synthesis_utilization.csv", SYNTH_UTIL_BASE)
        self._write("pr_h/metrics/synthesis_utilization.csv", SYNTH_UTIL_PR)
        self._write("base_h/metrics/gate_breakdown.txt", PNR_GATES_BASE)
        self._write("pr_h/metrics/gate_breakdown.txt", PNR_GATES_PR)
        self._write("base_h/metrics/pnr_utilization.csv", SYNTH_UTIL_BASE)
        self._write("pr_h/metrics/pnr_utilization.csv", SYNTH_UTIL_PR)
        self._write("base_h/metrics/pnr_gate_breakdown.txt", PNR_GATES_BASE)
        self._write("pr_h/metrics/pnr_gate_breakdown.txt", PNR_GATES_PR)
        self._write("base_h/metrics/pnr_timing.txt", PNR_TIMING_BASE)
        self._write("pr_h/metrics/pnr_timing.txt", PNR_TIMING_PR)

        artifacts = os.path.join(self.tmp, "artifacts")
        out_de1 = os.path.join(artifacts, "de1-soc-synthesis-metrics-diff-RV32I")
        out_h = os.path.join(artifacts, "hardening-metrics-diff-RV32I")
        md.main(["de1-soc", "--base-dir", base_de1, "--pr-dir", pr_de1, "--out-dir", out_de1])
        md.main(["hardening", "--base-dir", base_h, "--pr-dir", pr_h, "--out-dir", out_h])

        combined = os.path.join(self.tmp, "comparison.md")
        md.main(["aggregate", "--artifacts-dir", artifacts, "--output", combined])

        with open(combined, "r", encoding="utf-8") as f:
            text = f.read()
        self.assertIn("## \U0001f4ca Synthesis, Hardening & Benchmark Report Summary Diff", text)
        # Config section is collapsible and uncollapsed by default
        self.assertIn("<details open>\n<summary><h3><code>RV32I</code></h3></summary>", text)
        self.assertIn("#### DE1-SoC Synthesis", text)
        # DE1-SoC: Fitter Summary & Timing expanded, Fitter Resource Utilization by Entity collapsed
        self.assertIn("##### Fitter Summary", text)
        self.assertIn("<details>\n<summary><h5>Fitter Resource Utilization by Entity</h5></summary>", text)
        self.assertIn("##### Timing Analysis Summary", text)
        # Nangate45 Hardening: Utilization expanded, Gate Breakdown collapsed
        self.assertIn("#### Nangate45 Hardening", text)
        self.assertIn("##### Utilization by Entity", text)
        # Nangate45 PnR: Timing expanded, Utilization by Hierarchy & Gate Breakdown collapsed
        self.assertIn("#### Nangate45 Place & Route (OpenROAD)", text)
        self.assertIn("##### Timing, Area & Power (OpenSTA)", text)
        self.assertIn("<details>\n<summary><h5>Utilization by Hierarchy</h5></summary>", text)
        self.assertEqual(text.count("<details>\n<summary><h5>Gate Breakdown</h5></summary>"), 2)
        # Compact <picture> SVG legend (light + dark) instead of bulky text legend
        self.assertNotIn("Legend: \U0001f7e2", text)
        self.assertIn('srcset="comparison-svgs/legend-dark.svg"', text)
        self.assertIn('src="comparison-svgs/legend-light.svg"', text)
        self.assertIn('srcset="comparison-svgs/RV32I/de1-soc/fitter_summary-dark.svg"', text)
        self.assertIn('src="comparison-svgs/RV32I/de1-soc/fitter_summary-light.svg"', text)
        self.assertIn('src="comparison-svgs/RV32I/de1-soc/fitter_by_entity-light.svg"', text)
        self.assertIn('src="comparison-svgs/RV32I/de1-soc/timing_summary-light.svg"', text)

        # Verify every referenced SVG exists (both light & dark), has exact BASE_WIDTH, and shares font rules
        svg_dir = os.path.join(self.tmp, "comparison-svgs")
        for suffix, expected_bg in (("light", "#ffffff"), ("dark", "#0d1117")):
            legend_raw, legend_root = parse_svg_file(os.path.join(svg_dir, f"legend-{suffix}.svg"))
            self.assertEqual(int(legend_root.attrib["width"]), svg_table.BASE_WIDTH)
            self.assertEqual(int(legend_root.attrib["height"]), int(svg_table.LEGEND_HEIGHT))
            self.assertIn("Roboto Mono", legend_raw)
            self.assertIn(f"--bg: {expected_bg};", legend_raw)

            for rel in (
                f"RV32I/de1-soc/fitter_summary-{suffix}.svg",
                f"RV32I/de1-soc/fitter_by_entity-{suffix}.svg",
                f"RV32I/de1-soc/timing_summary-{suffix}.svg",
            ):
                raw, root = parse_svg_file(os.path.join(svg_dir, rel))
                self.assertEqual(int(root.attrib["width"]), svg_table.BASE_WIDTH)
                self.assertIn(f"font-size: {svg_table.FONT_PRIMARY:g}px;", raw)
                self.assertIn(f"font-size: {svg_table.FONT_SECONDARY:g}px;", raw)
                self.assertIn(f"--bg: {expected_bg};", raw)
                self.assertIn("Roboto Mono", raw)

    def test_benchmarks_coremark_embench_and_aggregate(self):
        coremark_base = """\
ISA Config             : RV32I/rv32i
Iterations             : 1
Timed Cycles           : 100000
Instructions Retired   : 80000
CPI (Cycles / Instret) : 1.2500
IPC (Instret / Cycle)  : 0.8000
CoreMark / MHz         : 10.0000
Stall Cycles (timed)   : 10000 (10.00%)
Flush Cycles (timed)   : 5000 (5.00%)
Total Sim Cycles       : 105000
Total Sim Instret      : 82000
"""
        coremark_pr = """\
ISA Config             : RV32I/rv32i
Iterations             : 1
Timed Cycles           : 95000
Instructions Retired   : 80000
CPI (Cycles / Instret) : 1.1875
IPC (Instret / Cycle)  : 0.8421
CoreMark / MHz         : 10.5263
Stall Cycles (timed)   : 8000 (8.42%)
Flush Cycles (timed)   : 5000 (5.26%)
Total Sim Cycles       : 100000
Total Sim Instret      : 82000
"""
        embench_base = """\
ISA Config: RV32I/rv32i
Benchmark        Status   Text(B)       Cycles      Instret      CPI     IPC  Stall%  Flush%
--------------------------------------------------------------------------------------------
aha-mont64       PASS        1200       500000       400000   1.2500  0.8000  10.00%   5.00%
crc32            PASS         800       200000       160000   1.2500  0.8000  10.00%   5.00%
old-bench        PASS         500       100000        80000   1.2500  0.8000  10.00%   5.00%
--------------------------------------------------------------------------------------------
TOTAL/AGG        3/3                    800000       640000   1.2500  0.8000  10.00%   5.00%
GEOMEAN                                                       1.2500  0.8000
"""
        embench_pr = """\
ISA Config: RV32I/rv32i
Benchmark        Status   Text(B)       Cycles      Instret      CPI     IPC  Stall%  Flush%
--------------------------------------------------------------------------------------------
aha-mont64       PASS        1200       480000       400000   1.2000  0.8333   8.00%   5.00%
crc32            PASS         800       200000       160000   1.2500  0.8000  10.00%   5.00%
new-bench        PASS         600       120000       100000   1.2000  0.8333   7.00%   4.00%
--------------------------------------------------------------------------------------------
TOTAL/AGG        3/3                    800000       660000   1.2121  0.8250   8.33%   4.80%
GEOMEAN                                                       1.2164  0.8221
"""
        base_b = os.path.join(self.tmp, "base_bench")
        pr_b = os.path.join(self.tmp, "pr_bench")
        self._write("base_bench/coremark_metrics.txt", coremark_base)
        self._write("pr_bench/coremark_metrics.txt", coremark_pr)
        self._write("base_bench/embench_metrics.txt", embench_base)
        self._write("pr_bench/embench_metrics.txt", embench_pr)

        artifacts = os.path.join(self.tmp, "bench_artifacts")
        out_b = os.path.join(artifacts, "benchmarks-metrics-diff-RV32I")
        md.main(["benchmarks", "--base-dir", base_b, "--pr-dir", pr_b, "--out-dir", out_b])

        _, cm_root = parse_svg_file(os.path.join(out_b, "coremark-light.svg"))
        self.assertEqual(int(cm_root.attrib["width"]), svg_table.BASE_WIDTH)
        cm_texts = svg_all_text(cm_root)
        self.assertIn("100,000 \u2192 95,000", cm_texts)
        self.assertIn("-5,000, -5.00%", cm_texts)
        self.assertIn("0.8000 \u2192 0.8421", cm_texts)
        self.assertIn("+0.0421, +5.26%", cm_texts)
        self.assertNotIn("Iterations", cm_texts)

        _, em_root = parse_svg_file(os.path.join(out_b, "embench-light.svg"))
        # Wide 8-changed-column Embench table splits into stacked bands at exact BASE_WIDTH
        self.assertEqual(int(em_root.attrib["width"]), svg_table.BASE_WIDTH)
        em_clips = list(em_root.iter(f"{SVG_NS}clipPath"))
        self.assertGreaterEqual(len(em_clips), 2)
        em_texts = svg_all_text(em_root)
        self.assertIn("aha-mont64", em_texts)
        self.assertNotIn("crc32", em_texts)
        self.assertIn("new-bench", em_texts)
        self.assertIn("old-bench", em_texts)
        self.assertIn("TOTAL/AGG", em_texts)
        self.assertIn("GEOMEAN", em_texts)

        combined = os.path.join(self.tmp, "bench_comparison.md")
        md.main(["aggregate", "--artifacts-dir", artifacts, "--output", combined])
        with open(combined, "r", encoding="utf-8") as f:
            agg_text = f.read()
        self.assertIn("#### Benchmarks (CPI / Cycles)", agg_text)
        self.assertIn('src="bench_comparison-svgs/RV32I/benchmarks/coremark-light.svg"', agg_text)
        self.assertIn('srcset="bench_comparison-svgs/RV32I/benchmarks/coremark-dark.svg"', agg_text)
        self.assertIn('src="bench_comparison-svgs/RV32I/benchmarks/embench-light.svg"', agg_text)
        self.assertIn('srcset="bench_comparison-svgs/RV32I/benchmarks/embench-dark.svg"', agg_text)

    def test_ecp5_cli_and_aggregate(self):
        ecp5_summary_base = """\
====================================================================
             ECP5 PLACE & ROUTE SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Device                       : LFE5U-25F-7BG256I

-- Device Resource Utilization -------------------------------------
LUT4 (TRELLIS_COMB)          :   5117 /  24288 ( 21.1%)
Registers (TRELLIS_FF)       :   1690 /  24288 (  7.0%)
Block RAM 18Kb (DP16KD)      :      2 /     56 (  3.6%)

-- Yosys Synthesis Primitives (pre-PnR) ----------------------------
CCU2C                        :     78
LUT4                         :   4937
====================================================================
"""
        ecp5_summary_pr = """\
====================================================================
             ECP5 PLACE & ROUTE SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Device                       : LFE5U-25F-7BG256I

-- Device Resource Utilization -------------------------------------
LUT4 (TRELLIS_COMB)          :   5000 /  24288 ( 20.6%)
Registers (TRELLIS_FF)       :   1690 /  24288 (  7.0%)
Block RAM 18Kb (DP16KD)      :      2 /     56 (  3.6%)

-- Yosys Synthesis Primitives (pre-PnR) ----------------------------
LUT4                         :   4800
PFUMX                        :     10
====================================================================
"""
        ecp5_util_base = """\
Hierarchy Node,LUT4 (TRELLIS_COMB),FF (TRELLIS_FF),BRAM (DP16KD),DSP (MULT18X18D),IO (TRELLIS_IO),Total Cells
top,5117,1690,2,0,14,6824
top.memory_map,135,97,2,0,0,234
"""
        ecp5_util_pr = """\
Hierarchy Node,LUT4 (TRELLIS_COMB),FF (TRELLIS_FF),BRAM (DP16KD),DSP (MULT18X18D),IO (TRELLIS_IO),Total Cells
top,5000,1690,2,0,14,6707
top.memory_map,135,97,2,0,0,234
"""
        ecp5_timing_base = """\
====================================================================
               ECP5 TIMING SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Clock                        : $glbnet$clk$TRELLIS_IO_IN
Target frequency             :     10.00 MHz (100.000 ns)
Achieved Fmax                :     33.47 MHz (29.877 ns)
Setup slack                  :   +70.123 ns
Timing status                : PASS

-- Worst Critical Path ---------------------------------------------
From                         : memory_map.M.1.0
To                           : core.id_to_ex_reg_TRELLIS_FF_Q_86
Logic delay                  :    12.385 ns (41.5%)
Routing delay                :    17.492 ns (58.5%)
Total path delay             :    29.877 ns (119 segments)
====================================================================
"""
        ecp5_timing_pr = """\
====================================================================
               ECP5 TIMING SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Clock                        : $glbnet$clk$TRELLIS_IO_IN
Target frequency             :     10.00 MHz (100.000 ns)
Achieved Fmax                :     36.00 MHz (27.778 ns)
Setup slack                  :   +72.222 ns
Timing status                : PASS

-- Worst Critical Path ---------------------------------------------
From                         : memory_map.M.1.0
To                           : core.ex_to_mem_reg_TRELLIS_FF_Q_12
Logic delay                  :    11.500 ns (41.4%)
Routing delay                :    16.278 ns (58.6%)
Total path delay             :    27.778 ns (110 segments)
====================================================================
"""
        base_e = os.path.join(self.tmp, "base_ecp5")
        pr_e = os.path.join(self.tmp, "pr_ecp5")
        self._write("base_ecp5/pnr_summary.txt", ecp5_summary_base)
        self._write("pr_ecp5/pnr_summary.txt", ecp5_summary_pr)
        self._write("base_ecp5/pnr_utilization.csv", ecp5_util_base)
        self._write("pr_ecp5/pnr_utilization.csv", ecp5_util_pr)
        self._write("base_ecp5/timing_summary.txt", ecp5_timing_base)
        self._write("pr_ecp5/timing_summary.txt", ecp5_timing_pr)

        artifacts = os.path.join(self.tmp, "ecp5_artifacts")
        out_e = os.path.join(artifacts, "ecp5-synthesis-metrics-diff-RV32I")
        md.main(["ecp5", "--base-dir", base_e, "--pr-dir", pr_e, "--out-dir", out_e])

        _, s_root = parse_svg_file(os.path.join(out_e, "pnr_summary-light.svg"))
        s_texts = svg_all_text(s_root)
        self.assertIn("LUT4 (TRELLIS_COMB)", s_texts)
        self.assertIn("5,117 \u2192 5,000", s_texts)
        self.assertIn("-117, -2.29%", s_texts)
        self.assertIn("PFUMX", s_texts)
        self.assertIn("NEW", s_texts)
        self.assertIn("CCU2C", s_texts)
        self.assertNotIn("Registers (TRELLIS_FF)", s_texts)

        _, u_root = parse_svg_file(os.path.join(out_e, "pnr_by_entity-light.svg"))
        self.assertEqual(int(u_root.attrib["width"]), svg_table.BASE_WIDTH)
        u_texts = svg_all_text(u_root)
        self.assertIn("top", u_texts)
        self.assertIn("6,824 \u2192 6,707", u_texts)
        self.assertNotIn("top.memory_map", u_texts)

        _, t_root = parse_svg_file(os.path.join(out_e, "timing_summary-light.svg"))
        t_texts = svg_all_text(t_root)
        self.assertIn("Achieved Fmax (MHz)", t_texts)
        self.assertIn("33.47 \u2192 36.00", t_texts)
        self.assertIn("+2.53, +7.56%", t_texts)
        self.assertIn("Setup slack (ns)", t_texts)
        self.assertNotIn("Target frequency (MHz)", t_texts)
        # Fmax up=good/up, Setup slack up=good/up, Logic/Routing/Total delay down=good/down
        self.assertEqual(
            svg_triangles(t_root),
            [
                ("good", "up"),
                ("good", "up"),
                ("good", "down"),
                ("good", "down"),
                ("good", "down"),
            ],
        )

        combined = os.path.join(self.tmp, "ecp5_comparison.md")
        md.main(["aggregate", "--artifacts-dir", artifacts, "--output", combined])
        with open(combined, "r", encoding="utf-8") as f:
            agg_text = f.read()
        self.assertIn("#### ECP5 Synthesis (LFE5U-25F-7BG256I)", agg_text)
        # ECP5 subsections all remain expanded (unchanged)
        self.assertIn("##### PnR Summary", agg_text)
        self.assertIn("##### Utilization by Entity", agg_text)
        self.assertIn("##### Timing Summary", agg_text)
        self.assertIn('src="ecp5_comparison-svgs/RV32I/ecp5/pnr_summary-light.svg"', agg_text)
        self.assertIn('srcset="ecp5_comparison-svgs/RV32I/ecp5/pnr_summary-dark.svg"', agg_text)
        self.assertIn('src="ecp5_comparison-svgs/RV32I/ecp5/pnr_by_entity-light.svg"', agg_text)
        self.assertIn('src="ecp5_comparison-svgs/RV32I/ecp5/timing_summary-light.svg"', agg_text)

    def test_fitter_local_only_diff_and_custom_image_base_url(self):
        base_csv = """\
Compilation Hierarchy Node,ALMs needed [=A-B+C],Full Hierarchy Name
|top,100.0 (10.0),|top
"""
        pr_csv = """\
Compilation Hierarchy Node,ALMs needed [=A-B+C],Full Hierarchy Name
|top,100.0 (12.0),|top
"""
        b = self._write("base_loc.csv", base_csv)
        p = self._write("pr_loc.csv", pr_csv)
        svg_dir = os.path.join(self.tmp, "loc_svgs")
        md.diff_fitter_by_entity(b, p, None, svg_dir=svg_dir)

        _, root = parse_svg_file(os.path.join(svg_dir, "fitter_by_entity-light.svg"))
        texts = svg_all_text(root)
        self.assertIn("10.0 \u2192 12.0", texts)
        self.assertIn("+2.0, +20.00% (local)", texts)
        self.assertEqual(svg_triangles(root), [("bad", "up")])

        # Verify aggregate with --image-base-url rewrites legend & table links (both light & dark)
        art = os.path.join(self.tmp, "url_art")
        out_de1 = os.path.join(art, "de1-soc-synthesis-metrics-diff-RV32I")
        self._write("base_u/output_files/utoss-risc-v.fit.summary", FIT_SUMMARY_BASE)
        self._write("pr_u/output_files/utoss-risc-v.fit.summary", FIT_SUMMARY_PR)
        md.main([
            "de1-soc",
            "--base-dir", os.path.join(self.tmp, "base_u"),
            "--pr-dir", os.path.join(self.tmp, "pr_u"),
            "--out-dir", out_de1,
        ])
        out_md = os.path.join(self.tmp, "url_out.md")
        md.main([
            "aggregate",
            "--artifacts-dir", art,
            "--output", out_md,
            "--image-base-url", "https://example.com/assets",
        ])
        with open(out_md, "r", encoding="utf-8") as f:
            txt = f.read()
        self.assertIn('srcset="https://example.com/assets/legend-dark.svg"', txt)
        self.assertIn('src="https://example.com/assets/legend-light.svg"', txt)
        self.assertIn('srcset="https://example.com/assets/RV32I/de1-soc/fitter_summary-dark.svg"', txt)
        self.assertIn('src="https://example.com/assets/RV32I/de1-soc/fitter_summary-light.svg"', txt)

    def test_publish_assets_sh_orphan_branch_publish_update_and_cleanup(self):
        script_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "../../.github/scripts/metrics-diff/publish_assets.sh",
            )
        )
        remote_bare = os.path.join(self.tmp, "remote.git")
        local_clone = os.path.join(self.tmp, "local-repo")
        subprocess.run(["git", "init", "--bare", "--quiet", remote_bare], check=True)
        subprocess.run(["git", "clone", "--quiet", remote_bare, local_clone], check=True)

        # Prepare SVG directories for PR 347 (v1 & v2) and PR 348
        pr347_v1 = os.path.join(self.tmp, "pr347_v1")
        pr347_v2 = os.path.join(self.tmp, "pr347_v2")
        pr348 = os.path.join(self.tmp, "pr348")
        self._write("pr347_v1/legend.svg", "<svg>legend-v1</svg>")
        self._write("pr347_v1/RV32I/de1-soc/old.svg", "<svg>old</svg>")
        self._write("pr347_v2/legend.svg", "<svg>legend-v2</svg>")
        self._write("pr348/legend.svg", "<svg>pr348</svg>")

        gh_out = os.path.join(self.tmp, "github_output.txt")
        env = dict(os.environ, GITHUB_OUTPUT=gh_out)

        def run_pub(*args):
            return subprocess.run(
                ["bash", script_path, *args],
                cwd=local_clone,
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )

        # 1. Initial publish creates orphan branch metrics-diff-assets
        r1 = run_pub("publish", "347", pr347_v1)
        sha1 = r1.stdout.strip().splitlines()[-1]
        self.assertEqual(len(sha1), 40)
        with open(gh_out, "r", encoding="utf-8") as f:
            self.assertIn(f"sha={sha1}", f.read())

        # 2. Idempotent re-publish with identical SVGs reuses same SHA
        r1_dup = run_pub("publish", "347", pr347_v1)
        self.assertEqual(r1_dup.stdout.strip().splitlines()[-1], sha1)

        # 3. Publishing PR 348 preserves PR 347 files
        r2 = run_pub("publish", "348", pr348)
        sha2 = r2.stdout.strip().splitlines()[-1]
        self.assertNotEqual(sha2, sha1)

        # 4. Updating PR 347 replaces stale files under pr-347/ without touching pr-348/
        r3 = run_pub("publish", "347", pr347_v2)
        sha3 = r3.stdout.strip().splitlines()[-1]
        ls_tree = subprocess.run(
            ["git", "--git-dir", remote_bare, "ls-tree", "-r", "--name-only", sha3],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        self.assertIn("pr-347/legend.svg", ls_tree)
        self.assertNotIn("pr-347/RV32I/de1-soc/old.svg", ls_tree)
        self.assertIn("pr-348/legend.svg", ls_tree)

        # 5. Cleanup PR 347 removes pr-347/ while leaving pr-348/ intact
        run_pub("cleanup", "347")
        ls_after = subprocess.run(
            ["git", "--git-dir", remote_bare, "ls-tree", "-r", "--name-only", "metrics-diff-assets"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        self.assertEqual(ls_after, ["pr-348/legend.svg"])

        # 6. Cleanup of non-existent PR succeeds cleanly
        run_pub("cleanup", "999")

    def test_post_comment_js_strips_full_reports_and_links_artifact(self):
        if shutil.which("node") is None:
            self.skipTest("node not installed")
        js_path = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__),
                "../../.github/scripts/metrics-diff/post_comment.js",
            )
        )
        script = f"""
        const {{ formatPrComment }} = require({js_path!r});
        const big = '<!-- FULL_REPORT_START -->\\n<details>\\n<summary>Full report: Big</summary>\\n' + 'x'.repeat(70000) + '\\n</details>\\n<!-- FULL_REPORT_END -->';
        const small = '<!-- FULL_REPORT_START -->\\n<details>\\n<summary>Full report: Small</summary>\\nhello\\n</details>\\n<!-- FULL_REPORT_END -->';
        const input = '## Header\\n<div style="overflow-x: auto"><img src="comparison-svgs/t.svg" width="880" height="120" style="max-width: none" alt="T"></div>\\n' + big + '\\n' + small;
        const out = formatPrComment(input, {{
          artifactUrl: 'https://example.com/run/1/artifacts/42',
          summaryUrl: 'https://example.com/run/1',
        }});
        if (out.length > 65000) process.exit(1);
        if (!out.includes('comparison-svgs/t.svg')) process.exit(2);
        if (out.includes('Full report: Big') || out.includes('Full report: Small')) process.exit(3);
        if (!out.includes('https://example.com/run/1/artifacts/42')) process.exit(4);
        if (!out.includes('https://example.com/run/1')) process.exit(5);
        console.log('OK len=' + out.length);
        """
        res = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        self.assertIn("OK len=", res.stdout)

    def test_de1_soc_multi_seed_10_seed_averaging_and_sorting(self):
        base_dir = os.path.join(self.tmp, "de1_base_10")
        pr_dir = os.path.join(self.tmp, "de1_pr_10")

        # 10 seeds on base: ALMs = 2150..2159 (mean 2154.5), Setup Slack = 2.000..2.090 (mean 2.045)
        # 10 seeds on PR:   ALMs = 2100..2109 (mean 2104.5), Setup Slack = 2.500..2.590 (mean 2.545)
        for seed in range(1, 11):
            b_alm = 2149 + seed
            p_alm = 2099 + seed
            b_slack = 2.000 + (seed - 1) * 0.010
            p_slack = 2.500 + (seed - 1) * 0.010
            b_alut = 1770 + seed
            p_alut = 1750 + seed

            self._write(
                f"de1_base_10/seed-{seed}/output_files/utoss-risc-v.fit.summary",
                FIT_SUMMARY_BASE.replace("2,160", f"{b_alm:,}"),
            )
            self._write(
                f"de1_pr_10/seed-{seed}/output_files/utoss-risc-v.fit.summary",
                FIT_SUMMARY_PR.replace("2,100", f"{p_alm:,}"),
            )
            self._write(
                f"de1_base_10/seed-{seed}/output_files/utoss-risc-v.sta.summary",
                STA_SUMMARY_BASE.replace("2.010", f"{b_slack:.3f}"),
            )
            self._write(
                f"de1_pr_10/seed-{seed}/output_files/utoss-risc-v.sta.summary",
                STA_SUMMARY_PR.replace("2.510", f"{p_slack:.3f}"),
            )
            self._write(
                f"de1_base_10/seed-{seed}/metrics/fitter_utilization.csv",
                FITTER_CSV_BASE.replace("1779 (1)", f"{b_alut} (1)"),
            )
            self._write(
                f"de1_pr_10/seed-{seed}/metrics/fitter_utilization.csv",
                FITTER_CSV_PR.replace("1750 (1)", f"{p_alut} (1)"),
            )

        # Verify numerical seed ordering (seed-10 after seed-9, not after seed-1)
        resolved = md.resolve_report_paths(pr_dir, "output_files/utoss-risc-v.fit.summary")
        self.assertEqual([lbl for lbl, _ in resolved], [f"seed-{i}" for i in range(1, 11)])

        out_dir = os.path.join(self.tmp, "de1_out_10")
        md.main(["de1-soc", "--base-dir", base_dir, "--pr-dir", pr_dir, "--out-dir", out_dir])

        with open(os.path.join(out_dir, "fitter_summary.md"), "r", encoding="utf-8") as f:
            fit_md = f.read()
        self.assertIn("*Averaged across 10 seeds*", fit_md)
        self.assertIn("PR Fitter Summary across 10 seeds:", fit_md)
        self.assertIn("seed-10", fit_md)
        # Ensure seed-10 appears after seed-9 in the breakdown header
        self.assertGreater(fit_md.index("seed-10"), fit_md.index("seed-9"))

        _, fit_root = parse_svg_file(os.path.join(out_dir, "fitter_summary-light.svg"))
        fit_texts = svg_all_text(fit_root)
        self.assertIn("2,154.5 \u2192 2,104.5", fit_texts)
        self.assertIn("-50.0, -2.32%", fit_texts)
        self.assertNotIn("Total pins", fit_texts)

        _, ent_root = parse_svg_file(os.path.join(out_dir, "fitter_by_entity-light.svg"))
        ent_texts = svg_all_text(ent_root)
        # Comb ALUTs averaged across 10 seeds: 1775.5 -> 1755.5
        self.assertIn("1,775.5 \u2192 1,755.5", ent_texts)
        self.assertIn("-20.0, -1.13%", ent_texts)

        _, sta_root = parse_svg_file(os.path.join(out_dir, "timing_summary-light.svg"))
        sta_texts = svg_all_text(sta_root)
        self.assertIn("2.045 \u2192 2.545", sta_texts)
        self.assertIn("+0.500, +24.45%", sta_texts)

    def test_ecp5_multi_seed_averaging_and_timing_status_counts(self):
        ecp5_summary_tmpl = """\
====================================================================
             ECP5 PLACE & ROUTE SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Device                       : LFE5U-25F-7BG256I

-- Device Resource Utilization -------------------------------------
LUT4 (TRELLIS_COMB)          :   {luts:4d} /  24288 ( 21.1%)
Registers (TRELLIS_FF)       :   1690 /  24288 (  7.0%)
====================================================================
"""
        ecp5_util_tmpl = """\
Hierarchy Node,LUT4 (TRELLIS_COMB),FF (TRELLIS_FF),BRAM (DP16KD),DSP (MULT18X18D),IO (TRELLIS_IO),Total Cells
top,{luts},1690,2,0,14,{total}
"""
        ecp5_timing_tmpl = """\
====================================================================
               ECP5 TIMING SUMMARY (LFE5U-25F-7BG256I)
====================================================================
Clock                        : $glbnet$clk$TRELLIS_IO_IN
Target frequency             :     10.00 MHz (100.000 ns)
Achieved Fmax                :     {fmax:5.2f} MHz (29.877 ns)
Setup slack                  :   +{slack:6.3f} ns
Timing status                : {status}

-- Worst Critical Path ---------------------------------------------
From                         : memory_map.M.1.0
To                           : core.id_to_ex_reg_TRELLIS_FF_Q_86
Logic delay                  :    {logic:6.3f} ns (41.5%)
Routing delay                :    {route:6.3f} ns (58.5%)
Total path delay             :    {total_d:6.3f} ns (119 segments)
====================================================================
"""
        base_dir = os.path.join(self.tmp, "ecp5_base_10")
        pr_dir = os.path.join(self.tmp, "ecp5_pr_10")
        for seed in range(1, 11):
            b_lut = 5100 + seed  # mean 5105.5
            p_lut = 5000 + seed  # mean 5005.5
            b_fmax = 30.00 + seed  # mean 35.50
            p_fmax = 32.00 + seed  # mean 37.50
            b_status = "PASS"
            p_status = "PASS" if seed <= 8 else "FAIL"  # 8/10 PASS

            self._write(f"ecp5_base_10/seed-{seed}/pnr_summary.txt", ecp5_summary_tmpl.format(luts=b_lut))
            self._write(f"ecp5_pr_10/seed-{seed}/pnr_summary.txt", ecp5_summary_tmpl.format(luts=p_lut))
            self._write(
                f"ecp5_base_10/seed-{seed}/pnr_utilization.csv",
                ecp5_util_tmpl.format(luts=b_lut, total=b_lut + 1706),
            )
            self._write(
                f"ecp5_pr_10/seed-{seed}/pnr_utilization.csv",
                ecp5_util_tmpl.format(luts=p_lut, total=p_lut + 1706),
            )
            self._write(
                f"ecp5_base_10/seed-{seed}/timing_summary.txt",
                ecp5_timing_tmpl.format(
                    fmax=b_fmax, slack=70.000, status=b_status, logic=12.000, route=18.000, total_d=30.000
                ),
            )
            self._write(
                f"ecp5_pr_10/seed-{seed}/timing_summary.txt",
                ecp5_timing_tmpl.format(
                    fmax=p_fmax, slack=72.000, status=p_status, logic=11.000, route=17.000, total_d=28.000
                ),
            )

        out_dir = os.path.join(self.tmp, "ecp5_out_10")
        md.main(["ecp5", "--base-dir", base_dir, "--pr-dir", pr_dir, "--out-dir", out_dir])

        with open(os.path.join(out_dir, "timing_summary.md"), "r", encoding="utf-8") as f:
            t_md = f.read()
        self.assertIn("*Averaged across 10 seeds*", t_md)
        self.assertIn("PR ECP5 Timing Summary across 10 seeds:", t_md)

        _, s_root = parse_svg_file(os.path.join(out_dir, "pnr_summary-light.svg"))
        s_texts = svg_all_text(s_root)
        self.assertIn("5,105.5 \u2192 5,005.5", s_texts)
        self.assertIn("-100.0, -1.96%", s_texts)

        _, u_root = parse_svg_file(os.path.join(out_dir, "pnr_by_entity-light.svg"))
        u_texts = svg_all_text(u_root)
        self.assertIn("5,105.5 \u2192 5,005.5", u_texts)

        _, t_root = parse_svg_file(os.path.join(out_dir, "timing_summary-light.svg"))
        t_texts = svg_all_text(t_root)
        self.assertIn("35.50 \u2192 37.50", t_texts)
        self.assertIn("PASS \u2192 8/10", t_texts)
        # Fmax up (good), Setup slack up (good), Timing status PASS->8/10 (bad/down),
        # Logic/Routing/Total delay down (good/down x3)
        self.assertEqual(
            svg_triangles(t_root),
            [
                ("good", "up"),
                ("good", "up"),
                ("bad", "down"),
                ("good", "down"),
                ("good", "down"),
                ("good", "down"),
            ],
        )

    def test_mixed_single_seed_baseline_vs_multi_seed_pr_and_no_baseline(self):
        # Legacy flat baseline (1 seed) vs 10-seed PR (first-PR migration case)
        base_flat = os.path.join(self.tmp, "base_flat")
        pr_10 = os.path.join(self.tmp, "pr_10")
        self._write("base_flat/output_files/utoss-risc-v.fit.summary", FIT_SUMMARY_BASE)
        for seed in range(1, 11):
            p_alm = 2099 + seed  # mean 2104.5
            self._write(
                f"pr_10/seed-{seed}/output_files/utoss-risc-v.fit.summary",
                FIT_SUMMARY_PR.replace("2,100", f"{p_alm:,}"),
            )

        out_dir = os.path.join(self.tmp, "mixed_out")
        md.main(["de1-soc", "--base-dir", base_flat, "--pr-dir", pr_10, "--out-dir", out_dir])
        with open(os.path.join(out_dir, "fitter_summary.md"), "r", encoding="utf-8") as f:
            mixed_md = f.read()
        self.assertIn("*Averaged across seeds (base: 1 seed, PR: 10 seeds)*", mixed_md)
        _, root = parse_svg_file(os.path.join(out_dir, "fitter_summary-light.svg"))
        self.assertIn("2,160.0 \u2192 2,104.5", svg_all_text(root))

        # No baseline with 10-seed PR still emits note + full per-seed breakdown
        out_nobase = os.path.join(self.tmp, "nobase_out")
        md.main(["de1-soc", "--base-dir", "", "--pr-dir", pr_10, "--out-dir", out_nobase])
        with open(os.path.join(out_nobase, "fitter_summary.md"), "r", encoding="utf-8") as f:
            nb_md = f.read()
        self.assertIn("*Averaged across 10 seeds*", nb_md)
        self.assertIn("*No baseline available*", nb_md)
        self.assertIn("PR Fitter Summary across 10 seeds:", nb_md)


if __name__ == "__main__":
    unittest.main()
