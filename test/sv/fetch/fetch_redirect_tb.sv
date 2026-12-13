`include "src/timescale.svh"

`include "test/sv/utils.svh"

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

    // 0x100..0x114: setup & not-taken BNE, then taken BEQ -> 0x124
    uut.u_memory.M[0]  = enc_addi(5'd1, 5'd0, 12'd5);      // 0x100: x1 = 5
    uut.u_memory.M[1]  = enc_addi(5'd2, 5'd0, 12'd5);      // 0x104: x2 = 5
    uut.u_memory.M[2]  = enc_addi(5'd3, 5'd0, 12'h160);    // 0x108: x3 = 0x160 (jalr/mtvec target)
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    uut.u_memory.M[3]  = enc_csrrw(5'd0, CSR_MTVEC, 5'd3); // 0x10c: mtvec = 0x160
`else
    uut.u_memory.M[3]  = 32'h0000_0013;                    // 0x10c: nop
`endif
    uut.u_memory.M[4]  = enc_bne (5'd1, 5'd2, 13'h20);     // 0x110: not taken (fall through)
    uut.u_memory.M[5]  = enc_beq (5'd1, 5'd2, 13'h10);     // 0x114: taken -> 0x124
    uut.u_memory.M[6]  = enc_addi(5'd31, 5'd0, 12'd999);   // 0x118: wrong-path poison
    uut.u_memory.M[7]  = enc_addi(5'd31, 5'd0, 12'd888);   // 0x11c: wrong-path poison
    uut.u_memory.M[8]  = 32'h0000_0013;                    // 0x120: nop

    // 0x124: JAL -> 0x140
    uut.u_memory.M[9]  = enc_jal (5'd5, 21'h1c);           // 0x124: x5 = 0x128, jump -> 0x140
    uut.u_memory.M[10] = enc_addi(5'd31, 5'd0, 12'd777);   // 0x128: wrong-path poison
    uut.u_memory.M[11] = enc_addi(5'd31, 5'd0, 12'd666);   // 0x12c: wrong-path poison

    // 0x140: ECALL (if Zicsr) or JALR -> 0x160
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    uut.u_memory.M[16] = 32'h0000_0073;                    // 0x140: ecall -> mtvec (0x160)
`else
    uut.u_memory.M[16] = enc_jalr(5'd6, 5'd3, 12'd0);      // 0x140: x6 = 0x144, jump -> 0x160
`endif
    uut.u_memory.M[17] = enc_addi(5'd31, 5'd0, 12'd555);   // 0x144: wrong-path poison
    uut.u_memory.M[18] = enc_addi(5'd31, 5'd0, 12'd444);   // 0x148: wrong-path poison

    // 0x160: handler / final landing pad
    uut.u_memory.M[24] = enc_addi(5'd7, 5'd0, 12'd77);     // 0x160: x7 = 77
    uut.u_memory.M[25] = enc_addi(5'd8, 5'd7, 12'd23);     // 0x164: x8 = 100
    uut.u_memory.M[26] = 32'h0000_0013;                    // 0x168: nop
    uut.u_memory.M[27] = 32'h0000_0013;                    // 0x16c: nop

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
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[5],  32'h0000_0128)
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

endmodule
