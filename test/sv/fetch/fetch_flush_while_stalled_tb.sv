`include "src/timescale.svh"

`include "test/sv/utils.svh"

// Verifies simultaneous stall_f && flush_f (flush overriding stall) plus an
// immediate post-redirect load-use stall on the full core.
//
// With Zicsr enabled, the pipeline naturally hits simultaneous stall_f && flush_f:
//   MEM: addi x1, x0, 7           (reg_write_m=1, rd_m=x1)
//   EX : jal  x0, +16             (pc_src_e=ALU_RESULT -> flush_f=1)
//   ID : csrrw x2, mscratch, x1   (rs1_d=x1==rd_m      -> csr_stall=1 -> stall_f=1)
module fetch_flush_while_stalled_tb;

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

  function automatic instr_t enc_jal(reg_t rd, logic [20:0] imm);
    begin
      if (imm[0] != 1'b0) $fatal(1, "Misaligned JAL offset");
      enc_jal = {imm[20], imm[10:1], imm[11], imm[19:12], rd, 7'b1101111};
    end
  endfunction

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
    bit saw_stall_and_flush;
    bit saw_post_redirect_stall;
    bit saw_redirect;

    reset                   = `TRUE;
    saw_stall_and_flush     = 1'b0;
    saw_post_redirect_stall = 1'b0;
    saw_redirect            = 1'b0;

    // 0x100: addi x1, x0, 7
    uut.u_memory.M[0] = enc_addi(5'd1, 5'd0, 12'd7);
    // 0x104: jal x0, +16 -> target 0x114
    uut.u_memory.M[1] = enc_jal (5'd0, 21'h10);
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    // 0x108: wrong-path CSR depending on x1 in MEM -> asserts stall_f while jal asserts flush_f!
    uut.u_memory.M[2] = enc_csrrw(5'd2, CSR_MSCRATCH, 5'd1);
`else
    uut.u_memory.M[2] = enc_addi(5'd2, 5'd1, 12'd99);
`endif
    uut.u_memory.M[3] = enc_addi(5'd31, 5'd0, 12'd999);  // 0x10c: wrong-path poison
    uut.u_memory.M[4] = 32'h0000_0013;                   // 0x110: nop

    // 0x114 (jump target): immediate load-use stall right after redirect!
    uut.u_memory.M[5] = enc_lw  (5'd4, 5'd0, 12'h180);   // 0x114: x4 = M[0x180] = 20
    uut.u_memory.M[6] = enc_add (5'd5, 5'd4, 5'd1);      // 0x118: x5 = 27 (load-use stall)
    uut.u_memory.M[7] = enc_addi(5'd6, 5'd5, 12'd3);     // 0x11c: x6 = 30
    uut.u_memory.M[8] = 32'h0000_0013;                   // 0x120: nop

    uut.u_memory.M[32] = 32'd20; // 0x180

    step_cycle(`TRUE);

    repeat (20) begin
      @(negedge clk);
      reset = `FALSE;
      #1;

      if (uut.core.ex_to_if_out.pc_src != PC_SRC__INCREMENT) begin
        saw_redirect = 1'b1;
      end
      if (uut.core.stall_f && uut.core.flush_f) begin
        saw_stall_and_flush = 1'b1;
      end
      if (saw_redirect && uut.core.stall_f && !uut.core.flush_f) begin
        saw_post_redirect_stall = 1'b1;
      end

      @(posedge clk);
      #1;

      // Flush must always take priority over stall in fetch_stage: after a
      // simultaneous stall_f && flush_f edge, PC must jump to 0x114 (not stall).
      if (saw_stall_and_flush && uut.core.flush_f && uut.core.ex_to_if_out.pc_src == PC_SRC__INCREMENT) begin
        `assert_equal(uut.i_bus.address, 32'h0000_0114)
      end
    end

    assert (saw_redirect)
      else $fatal(1, "Expected jal redirect to fire");
    assert (saw_post_redirect_stall)
      else $fatal(1, "Expected post-redirect load-use stall to fire");
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    assert (saw_stall_and_flush)
      else $fatal(1, "Expected simultaneous stall_f && flush_f to fire");
    `assert_equal(uut.core.u_csr_data.u_mscratch.u_csr_plugin.raw_value, 32'h0)
`endif

    // Wrong-path instructions must not commit; target instructions must commit cleanly.
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[1],  32'd7)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[2],  32'd0)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[31], 32'd0)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[4],  32'd20)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[5],  32'd27)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[6],  32'd30)

    $finish;
  end

  `SETUP_VCD_DUMP(fetch_flush_while_stalled_tb)

endmodule
