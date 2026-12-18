#!/usr/bin/env python3
"""Unit tests for scripts/waves (RV32I/Zicsr disassembler and VCD-to-WaveDrom generator)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from generate_timing_diagrams import discover_testbenches
from riscv_disasm import disassemble
from vcd_to_wavedrom import generate_wavedrom


SAMPLE_VCD = """\
$timescale 1ps $end
$scope module tb $end
$var wire 1 ! clk $end
$var wire 1 " reset $end
$var wire 1 # stall $end
$var wire 2 $ state [1:0] $end
$var wire 32 % pc [31:0] $end
$var wire 32 & instr [31:0] $end
$upscope $end
$enddefinitions $end
#0
0!
1"
0#
b00 $
b00000000000000000000000000000000 %
b00000000000000000000000000000000 &
#5000
1!
b00000000000000000000000100000000 %
#6000
0"
#10000
0!
#15000
1!
b01 $
b00000000000000000000000100000100 %
b00000000000100000000000010010011 &
#20000
0!
#25000
1!
1#
b00000000000000000000000100001000 %
b00000000000000000000000000010011 &
#30000
0!
#35000
1!
0#
b10 $
b00000000000000000000000100001000 %
b00000000000000000000000000010011 &
"""


class TestRiscvDisasm(unittest.TestCase):
    def test_specials_and_pseudos(self) -> None:
        self.assertEqual(disassemble(0x0000_0000), "bubble")
        self.assertEqual(disassemble(0x0000_0000, zero_label="flushed"), "flushed")
        self.assertEqual(disassemble(0x0000_0013), "nop")
        self.assertEqual(disassemble(0x0000_0073), "ecall")
        self.assertEqual(disassemble(0x3020_0073), "mret")
        # addi x1, x0, 7 -> li x1,7
        self.assertEqual(disassemble(0x0070_0093), "li x1,7")
        # addi x4, x3, 0 -> mv x4,x3
        self.assertEqual(disassemble(0x0001_8213), "mv x4,x3")

    def test_core_instructions(self) -> None:
        # lw x2, 0(x10)
        self.assertEqual(disassemble(0x0005_2103), "lw x2,0(x10)")
        # add x3, x2, x1
        self.assertEqual(disassemble(0x0011_01B3), "add x3,x2,x1")
        # beq x1, x2, +16
        self.assertEqual(disassemble(0x0020_8863), "beq x1,x2,+16")
        # jal x0, +16
        self.assertEqual(disassemble(0x0100_006F), "jal x0,+16")
        # csrrw x2, mscratch, x1
        self.assertEqual(disassemble(0x3400_9173), "csrrw x2,mscratch,x1")
        # csrrw x0, mtvec, x3 -> csrw mtvec,x3
        self.assertEqual(disassemble(0x3051_9073), "csrw mtvec,x3")
        # csrrs x4, mscratch, x0 -> csrr x4,mscratch
        self.assertEqual(disassemble(0x3400_2273), "csrr x4,mscratch")


class TestVcdToWavedrom(unittest.TestCase):
    def test_extract_and_format(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vcd = Path(td) / "sample.vcd"
            vcd.write_text(SAMPLE_VCD, encoding="utf-8")

            spec = {
                "clock": "tb.clk",
                "cycles": [0, 3],
                "head": {"text": "Sample", "tick": 0},
                "config": {"hscale": 3},
                "lanes": [
                    {"name": "clk", "kind": "clock"},
                    {"name": "stall", "signal": "tb.stall", "format": "bit"},
                    {
                        "name": "state",
                        "signal": "tb.state",
                        "format": "enum",
                        "enum": {"0": "START", "1": "SEND_TO_DECODE", "2": "STALL"},
                    },
                    {"name": "pc", "signal": "tb.pc", "format": "hex", "digits": 3, "node": "a..."},
                    {"name": "instr", "signal": "tb.instr", "format": "instr", "node": ".b.."},
                    {
                        "name": "next_stage",
                        "format": "pipe_stage_instr",
                        "prev_stage_signal": "tb.instr",
                        "flush_signal": "tb.stall",
                        "reset_signal": "tb.reset",
                        "flushed_label": "flushed",
                    },
                ],
                "edge": ["a~>b fetched"],
                "foot": {"text": "Footer"},
            }
            doc = generate_wavedrom(spec, vcd)
            by_name = {s["name"]: s for s in doc["signal"]}
            self.assertEqual(by_name["clk"]["wave"], "p...")
            self.assertEqual(by_name["stall"]["wave"], "0.10")
            self.assertEqual(by_name["state"]["wave"], "==.=")
            self.assertEqual(by_name["state"]["data"], ["START", "SEND_TO_DECODE", "STALL"])
            self.assertEqual(by_name["pc"]["wave"], "===.")
            self.assertEqual(by_name["pc"]["data"], ["0x100", "0x104", "0x108"])
            self.assertEqual(by_name["pc"]["node"], "a...")
            self.assertEqual(by_name["instr"]["wave"], "===.")
            self.assertEqual(by_name["instr"]["data"], ["bubble", "li x1,1", "nop"])
            self.assertEqual(by_name["next_stage"]["wave"], "=.==")
            self.assertEqual(by_name["next_stage"]["data"], ["bubble", "li x1,1", "flushed"])
            self.assertEqual(doc["edge"], ["a~>b fetched"])
            self.assertEqual(doc["foot"], {"text": "Footer"})

    def test_discover_testbenches(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "sub").mkdir()
            (root / "build").mkdir()
            (root / "sub" / "demo_tb.sv").write_text(
                '`WAVEDROM_BEGIN("demo_wave", "RV32I", "demo_tb.clk", 0, 4, "Demo", 3)\n',
                encoding="utf-8",
            )
            (root / "build" / "ignored_tb.sv").write_text(
                '`WAVEDROM_BEGIN("ignored", "RV32I", "x.clk", 0, 1, "No", 3)\n',
                encoding="utf-8",
            )
            found = discover_testbenches(root)
            self.assertEqual([(n, cfg, p.name) for n, cfg, p in found], [("demo_wave", "RV32I", "demo_tb.sv")])

    def test_missing_signal_raises(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            vcd = Path(td) / "sample.vcd"
            vcd.write_text(SAMPLE_VCD, encoding="utf-8")
            spec = {
                "clock": "tb.clk",
                "cycles": [0, 1],
                "lanes": [{"name": "bad", "signal": "tb.nonexistent", "format": "bit"}],
            }
            with self.assertRaises(KeyError):
                generate_wavedrom(spec, vcd)


if __name__ == "__main__":
    unittest.main()
