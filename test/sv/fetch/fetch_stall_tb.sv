`include "src/timescale.svh"

`include "test/sv/utils.svh"
`include "test/sv/wavedrom.svh"

// Verifies fetch_stage stall behavior on the full core:
//   - 1-cycle load-use stall (lw -> add)
//   - Multi-cycle (3-cycle) CSR hazard stall (when Zicsr is enabled)
//   - Back-to-back load-use stall
// Checks that every instruction enters IF/ID in exact program order with no
// dropped or duplicated instructions and correct architectural results.
module fetch_stall_tb;

  localparam addr_t BOOT_ADDR = 32'h0000_0100;
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  localparam logic [11:0] CSR_MSCRATCH = 12'h340;
`endif

  logic clk;
  logic reset;

  top #(
    .BOOT_ADDR ( BOOT_ADDR )
  ) uut
    ( .clk   ( clk   )
    , .reset ( reset )
    );

  function automatic instr_t enc_addi(reg_t rd, reg_t rs1, logic [11:0] imm);
    begin
      enc_addi = {imm, rs1, 3'b000, rd, 7'b0010011};
    end
  endfunction

  function automatic instr_t enc_add(reg_t rd, reg_t rs1, reg_t rs2);
    begin
      enc_add = {7'b0000000, rs2, rs1, 3'b000, rd, 7'b0110011};
    end
  endfunction

  function automatic instr_t enc_lw(reg_t rd, reg_t rs1, logic [11:0] imm);
    begin
      enc_lw = {imm, rs1, 3'b010, rd, 7'b0000011};
    end
  endfunction

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  function automatic instr_t enc_csr(logic [11:0] csr, reg_t rd, logic [2:0] funct3, reg_t rs1);
    begin
      enc_csr = {csr, rs1, funct3, rd, 7'b1110011};
    end
  endfunction
`endif

  initial begin
    clk = 1'b0;
    forever #5 clk = ~clk;
  end

  task automatic step_cycle(input logic rst_val);
    begin
      reset = rst_val;
      @(posedge clk);
      #1;
    end
  endtask

  initial begin
    instr_t prog [0:9];
    int     i;
    int     next_expected_idx;
    int     stall_cycles;
    int     cur_stall_run;
    int     max_stall_run;
    addr_t  held_imem_addr;
    instr_t held_if_instr;
    addr_t  held_if_pc;
    logic   was_stalled;

    reset             = `TRUE;
    next_expected_idx = 0;
    stall_cycles      = 0;
    cur_stall_run     = 0;
    max_stall_run     = 0;
    held_imem_addr    = 32'h0;
    held_if_instr     = 32'h0;
    held_if_pc        = 32'h0;
    was_stalled       = 1'b0;

    // Program starting at BOOT_ADDR = 0x100; data words at 0x180 (M[32]) & 0x184 (M[33]).
    prog[0] = enc_addi(5'd10, 5'd0, 12'h180);  // 0x100: x10 = 0x180
    prog[1] = enc_addi(5'd1, 5'd0, 12'd10);    // 0x104: x1  = 10
    prog[2] = enc_lw  (5'd2, 5'd10, 12'd0);    // 0x108: x2  = M[0x180] = 32
    prog[3] = enc_add (5'd3, 5'd2, 5'd1);      // 0x10c: x3  = 42  (1-cycle load-use stall)
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    prog[4] = enc_csr (CSR_MSCRATCH, 5'd0, 3'b001, 5'd3); // 0x110: mscratch = x3 (42)
    prog[5] = enc_csr (CSR_MSCRATCH, 5'd4, 3'b010, 5'd0); // 0x114: x4 = mscratch (3-cycle CSR stall)
`else
    prog[4] = enc_addi(5'd4, 5'd3, 12'd0);     // 0x110: x4  = 42
    prog[5] = 32'h0000_0013;                   // 0x114: nop
`endif
    prog[6] = enc_lw  (5'd5, 5'd10, 12'd4);    // 0x118: x5  = M[0x184] = 8
    prog[7] = enc_add (5'd6, 5'd5, 5'd4);      // 0x11c: x6  = 50  (back-to-back load-use stall)
    prog[8] = 32'h0000_0013;                   // 0x120: nop
    prog[9] = 32'h0000_0013;                   // 0x124: nop

    for (i = 0; i < 10; i = i + 1) begin
      uut.u_memory.M[i] = prog[i];
    end
    uut.u_memory.M[32] = 32'd32; // 0x180
    uut.u_memory.M[33] = 32'd8;  // 0x184

    // 1-cycle boot reset
    step_cycle(`TRUE);

    // Run until all 10 instructions have passed through IF/ID and drained to WB.
    repeat (28) begin
      // Before posedge: remember whether this cycle is stalling fetch/decode.
      @(negedge clk);
      reset = `FALSE;
      #1;
      if (uut.core.stall_f && !uut.core.flush_f) begin
        stall_cycles  = stall_cycles + 1;
        cur_stall_run = cur_stall_run + 1;
        if (cur_stall_run > max_stall_run) max_stall_run = cur_stall_run;
        held_imem_addr = uut.i_bus.address;
        held_if_pc     = uut.core.if_to_id_out.pc_cur;
        held_if_instr  = uut.core.if_to_id_out.instruction;
        was_stalled    = 1'b1;
      end else begin
        cur_stall_run = 0;
        was_stalled   = 1'b0;
      end

      @(posedge clk);
      #1;

      if (was_stalled) begin
        // During a stall, fetch must hold imem__address and if_to_id steady.
        `assert_equal(uut.i_bus.address,                 held_imem_addr)
        `assert_equal(uut.core.if_to_id_out.pc_cur,      held_if_pc)
        `assert_equal(uut.core.if_to_id_out.instruction, held_if_instr)
      end else if (uut.core.if_to_id_reg.instruction != 32'h0 && next_expected_idx < 10) begin
        // Every non-bubble beat accepted by Decode must match exact program order.
        `assert_equal(uut.core.if_to_id_reg.pc_cur,      BOOT_ADDR + addr_t'(next_expected_idx * 4))
        `assert_equal(uut.core.if_to_id_reg.instruction, prog[next_expected_idx])
        next_expected_idx = next_expected_idx + 1;
      end
    end

    `assert_equal(next_expected_idx, 10)
    assert (stall_cycles >= 2)
      else $fatal(1, "Expected at least 2 stall cycles, observed %0d", stall_cycles);
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    assert (max_stall_run >= 3)
      else $fatal(1, "Expected >=3 consecutive CSR stall cycles, observed %0d", max_stall_run);
`endif

    // Architectural verification
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[2], 32'd32)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[3], 32'd42)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[4], 32'd42)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[5], 32'd8)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[6], 32'd50)

    $finish;
  end

  `SETUP_VCD_DUMP(fetch_stall_tb)

  `WAVEDROM_BEGIN("fetch_stall", "RV32I", "fetch_stall_tb.clk", 2, 8,
                  "Fetch stage stall: lw x2,0(x10) in EX stalls add x3,x2,x1 in ID (cycle 3) and holds stalled_instr in STALL", 4)
    `WD_CLK("clk")
    `WD_SPACER
    `WD_BIT_NODE("stall_f", "fetch_stall_tb.uut.core.stall_f", "...a...")
    `WD_GROUP_BEGIN("FSM")
      `WD_ENUM_NODE("cur_state", "fetch_stall_tb.uut.core.u_fetch_stage.cur_state",
                    "{ \"0\": \"START\", \"1\": \"SEND_TO_DECODE\", \"2\": \"STALL\" }", "....b..")
      `WD_ENUM("next_state", "fetch_stall_tb.uut.core.u_fetch_stage.next_state",
               "{ \"0\": \"START\", \"1\": \"SEND_TO_DECODE\", \"2\": \"STALL\" }")
    `WD_GROUP_END
    `WD_SPACER
    `WD_GROUP_BEGIN("PC")
      `WD_HEX("pc_next", "fetch_stall_tb.uut.core.u_fetch_stage.pc_next", 3)
      `WD_HEX("pc_cur", "fetch_stall_tb.uut.core.u_fetch_stage.pc_cur", 3)
      `WD_HEX("pc_prev", "fetch_stall_tb.uut.core.u_fetch_stage.pc_prev", 3)
    `WD_GROUP_END
    `WD_SPACER
    `WD_HEX("imem address", "fetch_stall_tb.uut.core.u_fetch_stage.imem__address", 3)
    `WD_INSTR_NODE("imem data", "fetch_stall_tb.uut.core.u_fetch_stage.imem__data", "...c...")
    `WD_INSTR_NODE("stalled_instr", "fetch_stall_tb.uut.core.u_fetch_stage.stalled_instr", "....d..")
    `WD_SPACER
    `WD_GROUP_BEGIN("if_to_id")
      `WD_HEX("pc_cur", "fetch_stall_tb.uut.core.u_fetch_stage.pc_prev", 3)
      `WD_INSTR("instruction", "fetch_stall_tb.uut.core.u_fetch_stage.instr")
    `WD_GROUP_END
    `WD_SPACER
    `WD_INSTR("IF/ID register", "fetch_stall_tb.uut.core.u_decode_stage.instruction")
    `WD_PIPE_INSTR("ID/EX register",
                   "fetch_stall_tb.uut.core.u_decode_stage.instruction",
                   "fetch_stall_tb.uut.core.u_hazard_unit.flush_e",
                   "fetch_stall_tb.uut.core.u_hazard_unit.stall_e",
                   "fetch_stall_tb.reset", "bubble")
    `WD_EDGE("a->b enter STALL")
    `WD_EDGE("c~>d skid latch")
  `WAVEDROM_END

endmodule
