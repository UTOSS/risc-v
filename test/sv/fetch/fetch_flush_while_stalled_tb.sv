`include "src/timescale.svh"

`include "test/sv/utils.svh"
`include "test/sv/wavedrom.svh"

// Verifies simultaneous stall_f && flush_f (flush overriding stall) plus an
// immediate post-redirect load-use stall on the full core.
//
// With Zicsr enabled, the pipeline naturally hits simultaneous stall_f && flush_f:
//   MEM: addi x1, x0, 7           (reg_write_m=1, rd_m=x1)
//   EX : jal  x0, +32             (pc_src_e=ALU_RESULT -> flush_f=1)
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
    // 0x104: jal x0, +32 -> target 0x124 (non-sequential jump past 0x110..0x120)
    uut.u_memory.M[1] = enc_jal (5'd0, 21'h20);
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    // 0x108: wrong-path CSR depending on x1 in MEM -> asserts stall_f while jal asserts flush_f!
    uut.u_memory.M[2] = enc_csrrw(5'd2, CSR_MSCRATCH, 5'd1);
`else
    uut.u_memory.M[2] = enc_addi(5'd2, 5'd1, 12'd99);
`endif
    uut.u_memory.M[3] = enc_addi(5'd31, 5'd0, 12'd999);  // 0x10c: wrong-path poison
    uut.u_memory.M[4] = enc_addi(5'd31, 5'd0, 12'd888);  // 0x110: wrong-path poison
    uut.u_memory.M[5] = enc_addi(5'd31, 5'd0, 12'd777);  // 0x114: fall-through trap if mux fails

    // 0x124 (jump target): immediate load-use stall right after redirect!
    uut.u_memory.M[9]  = enc_lw  (5'd4, 5'd0, 12'h180);  // 0x124: x4 = M[0x180] = 20
    uut.u_memory.M[10] = enc_add (5'd5, 5'd4, 5'd1);     // 0x128: x5 = 27 (load-use stall)
    uut.u_memory.M[11] = enc_addi(5'd6, 5'd5, 12'd3);    // 0x12c: x6 = 30
    uut.u_memory.M[12] = 32'h0000_0013;                  // 0x130: nop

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
      // simultaneous stall_f && flush_f edge, PC must jump to 0x124 (not stall).
      if (saw_stall_and_flush && uut.core.flush_f && uut.core.ex_to_if_out.pc_src == PC_SRC__INCREMENT) begin
        `assert_equal(uut.i_bus.address, 32'h0000_0124)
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

  `WAVEDROM_BEGIN("fetch_flush_while_stalled", "RV32IZicsr", "fetch_flush_while_stalled_tb.clk", 2, 10,
                  "Flush overrides stall: jal x0,+32 in EX redirects 0x110->0x124 despite CSR stall at cycle 2, then lw stalls at cycle 6", 5)
    `WD_CLK("clk")
    `WD_SPACER
    `WD_GROUP_BEGIN("hazards")
      `WD_BIT_NODE("stall_f", "fetch_flush_while_stalled_tb.uut.core.stall_f", "......e..")
      `WD_BIT_NODE("flush_f", "fetch_flush_while_stalled_tb.uut.core.flush_f", "..a......")
    `WD_GROUP_END
    `WD_GROUP_BEGIN("FSM")
      `WD_ENUM_NODE("cur_state", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.cur_state",
                    "{ \"0\": \"START\", \"1\": \"SEND_TO_DECODE\", \"2\": \"STALL\" }", ".......f.")
      `WD_ENUM_NODE("next_state", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.next_state",
                    "{ \"0\": \"START\", \"1\": \"SEND_TO_DECODE\", \"2\": \"STALL\" }", "..b......")
    `WD_GROUP_END
    `WD_SPACER
    `WD_GROUP_BEGIN("PC")
      `WD_HEX_NODE("pc_next", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.pc_next", 3, "..c......")
      `WD_HEX_NODE("pc_cur", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.pc_cur", 3, "...d.....")
      `WD_HEX("pc_prev", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.pc_prev", 3)
    `WD_GROUP_END
    `WD_SPACER
    `WD_INSTR("imem data", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.imem__data")
    `WD_INSTR("stalled_instr", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.stalled_instr")
    `WD_INSTR("if_to_id.instr", "fetch_flush_while_stalled_tb.uut.core.u_fetch_stage.instr")
    `WD_SPACER
    `WD_INSTR_FLUSH("IF/ID register", "fetch_flush_while_stalled_tb.uut.core.u_decode_stage.instruction",
                    "fetch_flush_while_stalled_tb.uut.core.flush_f", "flushed")
    `WD_PIPE_INSTR("ID/EX register",
                   "fetch_flush_while_stalled_tb.uut.core.u_decode_stage.instruction",
                   "fetch_flush_while_stalled_tb.uut.core.u_hazard_unit.flush_e",
                   "fetch_flush_while_stalled_tb.uut.core.u_hazard_unit.stall_e",
                   "fetch_flush_while_stalled_tb.reset", "bubble")
    `WD_EDGE("a->b flush > stall")
    `WD_EDGE("c~>d redirect")
    `WD_EDGE("e->f post-redirect stall")
  `WAVEDROM_END

endmodule
