#!/usr/bin/env python3
"""Compact RV32I + Zicsr disassembler for timing diagrams."""

from __future__ import annotations

CSR_NAMES = {
    0x305: "mtvec",
    0x340: "mscratch",
    0x341: "mepc",
    0x342: "mcause",
    0xF14: "mhartid",
}

OP_BRANCH_MNEM = {
    0: "beq",
    1: "bne",
    4: "blt",
    5: "bge",
    6: "bltu",
    7: "bgeu",
}

OP_LOAD_MNEM = {
    0: "lb",
    1: "lh",
    2: "lw",
    4: "lbu",
    5: "lhu",
}

OP_STORE_MNEM = {
    0: "sb",
    1: "sh",
    2: "sw",
}

OP_IMM_MNEM = {
    0: "addi",
    2: "slti",
    3: "sltiu",
    4: "xori",
    6: "ori",
    7: "andi",
}

OP_REG_MNEM = {
    (0, 0x00): "add",
    (0, 0x20): "sub",
    (1, 0x00): "sll",
    (2, 0x00): "slt",
    (3, 0x00): "sltu",
    (4, 0x00): "xor",
    (5, 0x00): "srl",
    (5, 0x20): "sra",
    (6, 0x00): "or",
    (7, 0x00): "and",
}

OP_CSR_MNEM = {
    1: "csrrw",
    2: "csrrs",
    3: "csrrc",
    5: "csrrwi",
    6: "csrrsi",
    7: "csrrci",
}


def _sext(val: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (val & (sign - 1)) - (val & sign)


def _fmt_imm(val: int) -> str:
    if abs(val) >= 0x100 and (val % 16 == 0):
        return f"-0x{-val:x}" if val < 0 else f"0x{val:x}"
    return str(val)


def _fmt_offset(val: int) -> str:
    return f"+{val}" if val >= 0 else str(val)


def disassemble(word: int, zero_label: str = "bubble") -> str:
    """Disassemble a 32-bit RV32I/Zicsr instruction into a compact mnemonic string."""
    word &= 0xFFFF_FFFF
    if word == 0:
        return zero_label
    if word == 0x0000_0013:
        return "nop"
    if word == 0x0000_0073:
        return "ecall"
    if word == 0x0010_0073:
        return "ebreak"
    if word == 0x3020_0073:
        return "mret"

    opcode = word & 0x7F
    rd = (word >> 7) & 0x1F
    funct3 = (word >> 12) & 0x7
    rs1 = (word >> 15) & 0x1F
    rs2 = (word >> 20) & 0x1F
    funct7 = (word >> 25) & 0x7F

    if opcode == 0x37:  # LUI
        imm = word >> 12
        return f"lui x{rd},0x{imm:x}"

    if opcode == 0x17:  # AUIPC
        imm = word >> 12
        return f"auipc x{rd},0x{imm:x}"

    if opcode == 0x6F:  # JAL
        imm = (
            (((word >> 31) & 0x1) << 20)
            | (((word >> 21) & 0x3FF) << 1)
            | (((word >> 20) & 0x1) << 11)
            | (((word >> 12) & 0xFF) << 12)
        )
        off = _sext(imm, 21)
        return f"jal x{rd},{_fmt_offset(off)}"

    if opcode == 0x67 and funct3 == 0:  # JALR
        imm = _sext(word >> 20, 12)
        return f"jalr x{rd},{_fmt_imm(imm)}(x{rs1})"

    if opcode == 0x63:  # BRANCH
        imm = (
            (((word >> 31) & 0x1) << 12)
            | (((word >> 25) & 0x3F) << 5)
            | (((word >> 8) & 0xF) << 1)
            | (((word >> 7) & 0x1) << 11)
        )
        off = _sext(imm, 13)
        mnem = OP_BRANCH_MNEM.get(funct3, f"br{funct3}")
        return f"{mnem} x{rs1},x{rs2},{_fmt_offset(off)}"

    if opcode == 0x03:  # LOAD
        imm = _sext(word >> 20, 12)
        mnem = OP_LOAD_MNEM.get(funct3, f"ld{funct3}")
        return f"{mnem} x{rd},{_fmt_imm(imm)}(x{rs1})"

    if opcode == 0x23:  # STORE
        imm = _sext((((word >> 25) & 0x7F) << 5) | ((word >> 7) & 0x1F), 12)
        mnem = OP_STORE_MNEM.get(funct3, f"st{funct3}")
        return f"{mnem} x{rs2},{_fmt_imm(imm)}(x{rs1})"

    if opcode == 0x13:  # OP-IMM
        if funct3 == 1 and funct7 == 0x00:
            return f"slli x{rd},x{rs1},{rs2}"
        if funct3 == 5 and funct7 == 0x00:
            return f"srli x{rd},x{rs1},{rs2}"
        if funct3 == 5 and funct7 == 0x20:
            return f"srai x{rd},x{rs1},{rs2}"
        imm = _sext(word >> 20, 12)
        if funct3 == 0:
            if rs1 == 0:
                return f"li x{rd},{_fmt_imm(imm)}"
            if imm == 0:
                return f"mv x{rd},x{rs1}"
        mnem = OP_IMM_MNEM.get(funct3, f"opi{funct3}")
        return f"{mnem} x{rd},x{rs1},{_fmt_imm(imm)}"

    if opcode == 0x33:  # OP
        mnem = OP_REG_MNEM.get((funct3, funct7))
        if mnem:
            return f"{mnem} x{rd},x{rs1},x{rs2}"

    if opcode == 0x73 and funct3 in OP_CSR_MNEM:  # Zicsr
        csr_addr = (word >> 20) & 0xFFF
        csr = CSR_NAMES.get(csr_addr, f"0x{csr_addr:03x}")
        mnem = OP_CSR_MNEM[funct3]
        if funct3 >= 5:
            return f"{mnem} x{rd},{csr},{rs1}"
        if mnem == "csrrw" and rd == 0:
            return f"csrw {csr},x{rs1}"
        if mnem == "csrrs" and rs1 == 0:
            return f"csrr x{rd},{csr}"
        return f"{mnem} x{rd},{csr},x{rs1}"

    return f"0x{word:08x}"
