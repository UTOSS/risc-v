`include "src/timescale.svh"

`include "test/sv/utils.svh"
`include "test/sv/wavedrom.svh"

// Verifies fetch_stage redirect & 2-cycle flush behavior on the full core:
//   - Not-taken branch (fall-through, no flush)
//   - Taken BEQ, JAL, JALR, and ECALL via mtvec (when Zicsr is enabled)
//   - Wrong-path instructions behind every taken redirect are squashed
//   - Mid-run soft reset back to BOOT_ADDR with clean 1-cycle startup bubble
module fetch_redirect_tb;

  localparam addr_t BOOT_ADDR = 32'h0000_0100;
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  localparam logic [11:0] CSR_MTVEC = 12'h305;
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

  function automatic instr_t enc_beq(reg_t rs1, reg_t rs2, logic [12:0] imm);
    begin
      if (imm[0] != 1'b0) $fatal(1, "Misaligned BEQ offset");
      enc_beq = {imm[12], imm[10:5], rs2, rs1, 3'b000, imm[4:1], imm[11], 7'b1100011};
    end
  endfunction

  function automatic instr_t enc_bne(reg_t rs1, reg_t rs2, logic [12:0] imm);
    begin
      if (imm[0] != 1'b0) $fatal(1, "Misaligned BNE offset");
      enc_bne = {imm[12], imm[10:5], rs2, rs1, 3'b001, imm[4:1], imm[11], 7'b1100011};
    end
  endfunction

  function automatic instr_t enc_jal(reg_t rd, logic [20:0] imm);
    begin
      if (imm[0] != 1'b0) $fatal(1, "Misaligned JAL offset");
      enc_jal = {imm[20], imm[10:1], imm[11], imm[19:12], rd, 7'b1101111};
    end
  endfunction

`ifndef UTOSS_RISCV__ENABLE_ZICSR_EXT
  function automatic instr_t enc_jalr(reg_t rd, reg_t rs1, logic [11:0] imm);
    begin
      enc_jalr = {imm, rs1, 3'b000, rd, 7'b1100111};
    end
  endfunction
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  function automatic instr_t enc_csrrw(reg_t rd, logic [11:0] csr, reg_t rs1);
    begin
      enc_csrrw = {csr, rs1, 3'b001, rd, 7'b1110011};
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
    int redirects_seen;
    int flushes_seen;

    reset          = `TRUE;
    redirects_seen = 0;
    flushes_seen   = 0;

    // 0x100..0x114: setup & not-taken BNE, then taken BEQ -> 0x130
    uut.u_memory.M[0]  = enc_addi(5'd1, 5'd0, 12'd5);      // 0x100: x1 = 5
    uut.u_memory.M[1]  = enc_addi(5'd2, 5'd0, 12'd5);      // 0x104: x2 = 5
    uut.u_memory.M[2]  = enc_addi(5'd3, 5'd0, 12'h170);    // 0x108: x3 = 0x170 (jalr/mtvec target)
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    uut.u_memory.M[3]  = enc_csrrw(5'd0, CSR_MTVEC, 5'd3); // 0x10c: mtvec = 0x170
`else
    uut.u_memory.M[3]  = 32'h0000_0013;                    // 0x10c: nop
`endif
    uut.u_memory.M[4]  = enc_bne (5'd1, 5'd2, 13'h20);     // 0x110: not taken (fall through)
    uut.u_memory.M[5]  = enc_beq (5'd1, 5'd2, 13'h1c);     // 0x114: taken -> 0x130
    uut.u_memory.M[6]  = enc_addi(5'd31, 5'd0, 12'd999);   // 0x118: wrong-path poison
    uut.u_memory.M[7]  = enc_addi(5'd31, 5'd0, 12'd888);   // 0x11c: wrong-path poison
    uut.u_memory.M[8]  = enc_addi(5'd31, 5'd0, 12'd850);   // 0x120: wrong-path poison
    uut.u_memory.M[9]  = enc_addi(5'd31, 5'd0, 12'd800);   // 0x124: fall-through trap if mux fails

    // 0x130: JAL -> 0x150
    uut.u_memory.M[12] = enc_jal (5'd5, 21'h20);           // 0x130: x5 = 0x134, jump -> 0x150
    uut.u_memory.M[13] = enc_addi(5'd31, 5'd0, 12'd777);   // 0x134: wrong-path poison
    uut.u_memory.M[14] = enc_addi(5'd31, 5'd0, 12'd666);   // 0x138: wrong-path poison
    uut.u_memory.M[15] = enc_addi(5'd31, 5'd0, 12'd650);   // 0x13c: wrong-path poison
    uut.u_memory.M[16] = enc_addi(5'd31, 5'd0, 12'd600);   // 0x140: fall-through trap

    // 0x150: ECALL (if Zicsr) or JALR -> 0x170
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    uut.u_memory.M[20] = 32'h0000_0073;                    // 0x150: ecall -> mtvec (0x170)
`else
    uut.u_memory.M[20] = enc_jalr(5'd6, 5'd3, 12'd0);      // 0x150: x6 = 0x154, jump -> 0x170
`endif
    uut.u_memory.M[21] = enc_addi(5'd31, 5'd0, 12'd555);   // 0x154: wrong-path poison
    uut.u_memory.M[22] = enc_addi(5'd31, 5'd0, 12'd444);   // 0x158: wrong-path poison
    uut.u_memory.M[23] = enc_addi(5'd31, 5'd0, 12'd450);   // 0x15c: wrong-path poison
    uut.u_memory.M[24] = enc_addi(5'd31, 5'd0, 12'd400);   // 0x160: fall-through trap

    // 0x170: handler / final landing pad
    uut.u_memory.M[28] = enc_addi(5'd7, 5'd0, 12'd77);     // 0x170: x7 = 77
    uut.u_memory.M[29] = enc_addi(5'd8, 5'd7, 12'd23);     // 0x174: x8 = 100
    uut.u_memory.M[30] = 32'h0000_0013;                    // 0x178: nop
    uut.u_memory.M[31] = 32'h0000_0013;                    // 0x17c: nop

    // Boot reset
    step_cycle(`TRUE);

    // Run through all redirects
    repeat (32) begin
      @(negedge clk);
      reset = `FALSE;
      #1;
      if (uut.core.ex_to_if_out.pc_src != PC_SRC__INCREMENT) begin
        redirects_seen = redirects_seen + 1;
        `assert_equal(uut.core.flush_f, 1'b1)
        `assert_equal(uut.core.flush_d, 1'b1)
      end
      if (uut.core.flush_f) flushes_seen = flushes_seen + 1;
      @(posedge clk);
      #1;
    end

    assert (redirects_seen == 3)
      else $fatal(1, "Expected 3 redirects (beq, jal, jalr/ecall), observed %0d", redirects_seen);
    assert (flushes_seen == 6)
      else $fatal(1, "Expected 6 flush cycles (2 per redirect), observed %0d", flushes_seen);

    // Wrong-path poison register x31 must remain untouched; landing-pad regs must commit.
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[31], 32'd0)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[5],  32'h0000_0134)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[7],  32'd77)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[8],  32'd100)

    // Mid-run soft reset while PC != BOOT_ADDR: must cleanly restart at BOOT_ADDR
    // with a 1-cycle startup bubble and never leak stale instructions.
    assert (uut.i_bus.address != BOOT_ADDR)
      else $fatal(1, "Expected PC != BOOT_ADDR before mid-run soft reset");

    step_cycle(`TRUE);
    `assert_equal(uut.i_bus.address,                 BOOT_ADDR)
    `assert_equal(uut.core.if_to_id_out.instruction, 32'h0)
    `assert_equal(uut.core.if_to_id_reg.instruction, 32'h0)

    step_cycle(`FALSE);
    `assert_equal(uut.i_bus.address,                 BOOT_ADDR + 32'h4)
    `assert_equal(uut.core.if_to_id_out.pc_cur,      BOOT_ADDR)
    `assert_equal(uut.core.if_to_id_out.instruction, uut.u_memory.M[0])

    step_cycle(`FALSE);
    `assert_equal(uut.core.if_to_id_reg.pc_cur,      BOOT_ADDR)
    `assert_equal(uut.core.if_to_id_reg.instruction, uut.u_memory.M[0])

    $finish;
  end

  `SETUP_VCD_DUMP(fetch_redirect_tb)

  `WAVEDROM_BEGIN("fetch_flush", "RV32I", "fetch_redirect_tb.clk", 5, 11,
                  "Fetch stage flush: taken beq x1,x2,+28 redirects PC from 0x120 to 0x130 and flushes IF/ID for two cycles", 4)
    `WD_CLK("clk")
    `WD_SPACER
    `WD_GROUP_BEGIN("ex_to_if")
      `WD_ENUM("pc_src", "fetch_redirect_tb.uut.core.u_execute_stage.pc_src",
               "{ \"0\": \"INCREMENT\", \"1\": \"ALU_RESULT\", \"2\": \"MTVEC\" }")
      `WD_HEX_WHEN_NZ_NODE("pc_target", "fetch_redirect_tb.uut.core.u_execute_stage.pc_target", 3,
                           "fetch_redirect_tb.uut.core.u_execute_stage.pc_src", "...a...")
    `WD_GROUP_END
    `WD_SPACER
    `WD_BIT("flush_f", "fetch_redirect_tb.uut.core.flush_f")
    `WD_SPACER
    `WD_GROUP_BEGIN("PC")
      `WD_HEX("pc_next", "fetch_redirect_tb.uut.core.u_fetch_stage.pc_next", 3)
      `WD_HEX_NODE("pc_cur", "fetch_redirect_tb.uut.core.u_fetch_stage.pc_cur", 3, "....b..")
      `WD_HEX("pc_prev", "fetch_redirect_tb.uut.core.u_fetch_stage.pc_prev", 3)
    `WD_GROUP_END
    `WD_SPACER
    `WD_HEX_NODE("imem address", "fetch_redirect_tb.uut.core.u_fetch_stage.imem__address", 3, "....c..")
    `WD_INSTR_NODE("imem data", "fetch_redirect_tb.uut.core.u_fetch_stage.imem__data", ".....d.")
    `WD_SPACER
    `WD_GROUP_BEGIN("if_to_id")
      `WD_HEX("pc_cur", "fetch_redirect_tb.uut.core.u_fetch_stage.pc_prev", 3)
      `WD_INSTR("instruction", "fetch_redirect_tb.uut.core.u_fetch_stage.instr")
    `WD_GROUP_END
    `WD_SPACER
    `WD_INSTR_FLUSH("IF/ID register", "fetch_redirect_tb.uut.core.u_decode_stage.instruction",
                    "fetch_redirect_tb.uut.core.flush_f", "flushed")
    `WD_PIPE_INSTR("ID/EX register",
                   "fetch_redirect_tb.uut.core.u_decode_stage.instruction",
                   "fetch_redirect_tb.uut.core.u_hazard_unit.flush_e",
                   "fetch_redirect_tb.uut.core.u_hazard_unit.stall_e",
                   "fetch_redirect_tb.reset", "flushed")
    `WD_EDGE("a~>b redirect")
    `WD_EDGE("c~>d target fetched")
  `WAVEDROM_END

endmodule
