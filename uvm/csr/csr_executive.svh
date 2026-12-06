// The CSR executive: a small resident program that lets the testbench run
// one CSR instruction at a time without resetting the core (reset clears
// the CSRs, so it can only happen once per test).
//
// Memory map (byte addresses, all below 0x800 so loads and stores can use
// x0 as the base):
//   0x000 EXEC      boot, then the polling loop
//   0x100 SLOT      the CSR instruction under test, written by the TB
//   0x104           jalr x0, 0(ra)  (return to the loop)
//   0x140 HANDLER   trap handler: records mcause, returns through ra
//   0x200 MBOX_CMD  TB writes 1 to request an access; the core clears it
//   0x204 MBOX_WDATA  rs1 value (in t1)
//   0x208 MBOX_RDATA  rd value (from t2) after the access
//   0x20C MBOX_TRAP   set to 1 by the handler if the access trapped
//   0x210 MBOX_CAUSE  mcause seen by the handler
//   0x214 MBOX_READY  set to 1 once the executive has booted
//
// Loop, after boot (mtvec = HANDLER, READY = 1):
//   poll: lw t0, CMD ; beq t0, x0, poll
//         lw t1, WDATA ; jal ra, SLOT
//         sw t2, RDATA ; sw x0, CMD ; j poll
//
// The core reaches SLOT only after it has loaded CMD != 0, and the TB
// writes SLOT before CMD, so the core never runs a stale instruction.
// The core has no mret, so the handler returns with jalr through ra.
//
// Precaution: a test that writes mtvec moves the trap handler. Restore
// mtvec to HANDLER before any access that may trap.

class csr_executive;
  localparam int unsigned EXEC = 'h000;
  localparam int unsigned SLOT = 'h100;
  localparam int unsigned HANDLER = 'h140;
  localparam int unsigned MBOX_CMD = 'h200;
  localparam int unsigned MBOX_WDATA = 'h204;
  localparam int unsigned MBOX_RDATA = 'h208;
  localparam int unsigned MBOX_TRAP = 'h20C;
  localparam int unsigned MBOX_CAUSE = 'h210;
  localparam int unsigned MBOX_READY = 'h214;

  localparam int unsigned CSR_MTVEC = 'h305;
  localparam int unsigned CSR_MCAUSE = 'h342;

  // Registers used by the executive. Tests must not depend on them.
  localparam int RA = 1;   // return address from SLOT
  localparam int T0 = 5;   // command
  localparam int T1 = 6;   // rs1 operand
  localparam int T2 = 7;   // rd result
  localparam int T3 = 28;  // scratch (boot)
  localparam int T4 = 29;  // scratch (handler)
  localparam int T5 = 30;  // scratch (handler)

  static function core_program_item build_image();
    core_program_item p = core_program_item::type_id::create("csr_executive");
    int unsigned pc = EXEC;
    int unsigned poll;

    // Boot: install the trap handler and announce readiness.
    pc = put(p, pc, rv32_encoder::addi(T3, 0, HANDLER));
    pc = put(p, pc, rv32_encoder::csr(CSR_MTVEC, 0, rv32_encoder::CSRRW, T3));
    pc = put(p, pc, rv32_encoder::addi(T0, 0, 1));
    pc = put(p, pc, rv32_encoder::sw(T0, 0, MBOX_READY));

    // Polling loop
    poll = pc;
    pc = put(p, pc, rv32_encoder::lw(T0, 0, MBOX_CMD));
    pc = put(p, pc, rv32_encoder::beq(T0, 0, int'(poll) - int'(pc)));
    pc = put(p, pc, rv32_encoder::lw(T1, 0, MBOX_WDATA));
    pc = put(p, pc, rv32_encoder::jal(RA, int'(SLOT) - int'(pc)));
    pc = put(p, pc, rv32_encoder::sw(T2, 0, MBOX_RDATA));
    pc = put(p, pc, rv32_encoder::sw(0, 0, MBOX_CMD));
    pc = put(p, pc, rv32_encoder::jal(0, int'(poll) - int'(pc)));
    if (pc > SLOT) `uvm_fatal("CSR_EXEC", "executive overlaps SLOT")

    // SLOT starts as a NOP; the TB replaces it before each access.
    pc = SLOT;
    pc = put(p, pc, rv32_encoder::NOP);
    pc = put(p, pc, rv32_encoder::jalr(0, RA, 0));

    // Trap handler: record the cause, flag the trap, return to the loop.
    pc = HANDLER;
    pc = put(p, pc, rv32_encoder::csr(CSR_MCAUSE, T4, rv32_encoder::CSRRS, 0));
    // Known RTL bug: a CSR read result used by the very next instruction is
    // forwarded from the MEM stage as the ALU result instead of the CSR value
    // (see csr_read_use_test). The NOP keeps the bench independent of it.
    pc = put(p, pc, rv32_encoder::NOP);
    pc = put(p, pc, rv32_encoder::sw(T4, 0, MBOX_CAUSE));
    pc = put(p, pc, rv32_encoder::addi(T5, 0, 1));
    pc = put(p, pc, rv32_encoder::sw(T5, 0, MBOX_TRAP));
    pc = put(p, pc, rv32_encoder::jalr(0, RA, 0));

    // Unused words load as NOPs, so the mailbox must be zeroed explicitly.
    for (int unsigned a = MBOX_CMD; a <= MBOX_READY; a += 4) p.put_word(a / 4, 0);
    return p;
  endfunction

  // The SLOT instruction for one access: <op> t2, csr, t1 (or the immediate),
  // or the raw instruction for CSR_RAW.
  static function bit [31:0] slot_instruction(csr_item it);
    int rs1;
    if (it.op == CSR_RAW) return it.raw_instr;
    if (it.is_immediate()) rs1 = it.wdata[4:0];
    else if (it.rs1_is_x0) rs1 = 0;
    else rs1 = T1;
    return rv32_encoder::csr(it.addr, T2, int'(it.op), rs1);
  endfunction

  // Store one instruction at pc; returns the next pc.
  local static function int unsigned put(core_program_item p, int unsigned pc, bit [31:0] word);
    p.put_word(pc / 4, word);
    return pc + 4;
  endfunction
endclass
