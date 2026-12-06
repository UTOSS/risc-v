// Builds the ECALL scenario programs and their expected results.
//
// Every program writes `handler` into mtvec, then runs one scenario:
//   mode 0: ECALL traps to the handler, which reads mepc/mcause into x10/x11
//   mode 1: a taken jump skips the ECALL, so its side effects must be squashed
//   mode 2: a CSR read of an unimplemented address must not act like an ECALL
// The word at 0x300 is a sentinel that a wrong-path store would overwrite.

class ecall_program_factory;
  localparam int MODE_TRAP = 0;
  localparam int MODE_WRONG_PATH = 1;
  localparam int MODE_DECODE_NEGATIVE = 2;

  static function core_program_item create(int mode, int padding = 8, bit [31:0] handler = 'h100);
    core_program_item p = core_program_item::type_id::create("program");
    bit [31:0] code[0:24];
    int n = 0;
    p.mode = mode;
    p.handler = handler;
    p.put_word('h300 / 4, 'ha5a5_5a5a);

    code[n++] = rv32_encoder::NOP; code[n++] = rv32_encoder::NOP; code[n++] = rv32_encoder::NOP;
    code[n++] = rv32_encoder::addi(1, 0, handler);
    code[n++] = rv32_encoder::csr('h305, 0, rv32_encoder::CSRRW, 1);       // mtvec = handler
    repeat (padding) code[n++] = rv32_encoder::NOP;
    code[n++] = rv32_encoder::addi(5, 0, 'h55);
    p.ecall_pc = n * 4;
    p.add_expected_write(1, handler);
    p.add_expected_write(5, 'h55);

    case (mode)
      MODE_TRAP: begin
        code[n++] = rv32_encoder::ECALL;
        code[n++] = rv32_encoder::sw(5, 0, 'h300);
        code[n++] = rv32_encoder::addi(6, 0, 'h66);
        code[n++] = rv32_encoder::csr('h341, 0, rv32_encoder::CSRRW, 5);
        code[n++] = rv32_encoder::SPIN;
        p.expected_traps[0] = '{1'b1, p.ecall_pc, 1'b1, 32'd11, 2'd2, handler, handler};
        p.expected_trap_count = 1;
        p.add_expected_write(10, p.ecall_pc);
        p.add_expected_write(11, 11);
        p.add_expected_write(31, 1);
      end
      MODE_WRONG_PATH: begin
        code[n++] = rv32_encoder::jal(0, 16);
        code[n++] = rv32_encoder::ECALL;
        code[n++] = rv32_encoder::sw(5, 0, 'h300);
        code[n++] = rv32_encoder::addi(6, 0, 'h66);
        code[n++] = rv32_encoder::addi(31, 0, 1);
        code[n++] = rv32_encoder::SPIN;
        p.add_expected_write(31, 1);
      end
      MODE_DECODE_NEGATIVE: begin
        code[n++] = rv32_encoder::csr(0, 7, rv32_encoder::CSRRS, 0);
        code[n++] = rv32_encoder::addi(31, 0, 1);
        code[n++] = rv32_encoder::SPIN;
        p.add_expected_write(7, 0);
        p.add_expected_write(31, 1);
      end
      default: `uvm_fatal("BAD_MODE", "unsupported ECALL program mode")
    endcase

    if (n * 4 >= handler || handler >= 'h300 - 32)
      `uvm_fatal("BAD_HANDLER", "program/handler overlaps or handler overlaps sentinel")
    for (int i = 0; i < n; i++) p.put_word(i, code[i]);

    // Trap handler: x10 = mepc, x11 = mcause, signal completion, spin.
    p.put_word(handler / 4 + 0, rv32_encoder::csr('h341, 10, rv32_encoder::CSRRS, 0));
    p.put_word(handler / 4 + 1, rv32_encoder::csr('h342, 11, rv32_encoder::CSRRS, 0));
    p.put_word(handler / 4 + 2, rv32_encoder::addi(31, 0, 1));
    p.put_word(handler / 4 + 3, rv32_encoder::SPIN);
    return p;
  endfunction
endclass
