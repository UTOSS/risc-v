`include "src/timescale.svh"

`include "test/sv/utils.svh"
`include "test/sv/wavedrom.svh"

// Verifies fetch_stage boot from non-zero BOOT_ADDR, 1-cycle synchronous imem
// startup bubble (no double-fetch), and sequential PC/instruction streaming
// across the IF -> IF/ID boundary on the full core.
module fetch_sequential_tb;

  localparam addr_t BOOT_ADDR = 32'h0000_0100;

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

  // Start clk low so t=0 does not trigger a posedge; the first posedge is at t=5ns.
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
    instr_t prog [0:7];
    int     i;

    reset = `TRUE;

    prog[0] = enc_addi(5'd1, 5'd0, 12'd1);   // 0x100: x1 = 1
    prog[1] = enc_addi(5'd2, 5'd0, 12'd2);   // 0x104: x2 = 2
    prog[2] = enc_addi(5'd3, 5'd0, 12'd3);   // 0x108: x3 = 3
    prog[3] = enc_add (5'd4, 5'd1, 5'd2);    // 0x10c: x4 = 3
    prog[4] = enc_add (5'd5, 5'd3, 5'd4);    // 0x110: x5 = 6
    prog[5] = enc_addi(5'd6, 5'd5, 12'd10);  // 0x114: x6 = 16
    prog[6] = 32'h0000_0013;              // 0x118: nop
    prog[7] = 32'h0000_0013;              // 0x11c: nop

    for (i = 0; i < 8; i = i + 1) begin
      uut.u_memory.M[i] = prog[i];
    end

    // Cycle 0: 1-cycle synchronous reset -> pc_cur <= BOOT_ADDR, cur_state <= START.
    step_cycle(`TRUE);

    // After reset posedge (during cycle 1, STATE__START):
    //   - imem_address is BOOT_ADDR
    //   - imem read_data has NOT returned M[BOOT_ADDR] yet (1-cycle sync lag)
    //   - fetch outputs startup bubble 0, IF/ID reg is 0
    `assert_equal(uut.i_bus.address,               BOOT_ADDR)
    `assert_equal(uut.i_bus.read_data,             32'h0)
    `assert_equal(uut.core.if_to_id_out.instruction, 32'h0)
    `assert_equal(uut.core.if_to_id_reg.instruction, 32'h0)

    // Cycle 1 posedge: imem latches M[BOOT_ADDR], IF/ID latches startup bubble.
    step_cycle(`FALSE);
    `assert_equal(uut.i_bus.address,                 BOOT_ADDR + 32'h4)
    `assert_equal(uut.i_bus.read_data,               prog[0])
    `assert_equal(uut.core.if_to_id_out.pc_cur,      BOOT_ADDR)
    `assert_equal(uut.core.if_to_id_out.pc_plus_4,   BOOT_ADDR + 32'h4)
    `assert_equal(uut.core.if_to_id_out.instruction, prog[0])
    `assert_equal(uut.core.if_to_id_reg.instruction, 32'h0)

    // Cycles 2..9: each instruction enters IF/ID exactly once in sequential order.
    for (i = 0; i < 8; i = i + 1) begin
      step_cycle(`FALSE);
      `assert_equal(uut.core.stall_f,                  1'b0)
      `assert_equal(uut.core.flush_f,                  1'b0)
      `assert_equal(uut.core.if_to_id_reg.pc_cur,      BOOT_ADDR + addr_t'(i * 4))
      `assert_equal(uut.core.if_to_id_reg.pc_plus_4,   BOOT_ADDR + addr_t'((i + 1) * 4))
      `assert_equal(uut.core.if_to_id_reg.instruction, prog[i])
    end

    // Drain pipeline through WB and verify architectural results (catches double-fetch).
    repeat (5) step_cycle(`FALSE);

    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[1], 32'd1)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[2], 32'd2)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[3], 32'd3)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[4], 32'd3)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[5], 32'd6)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[6], 32'd16)

    $finish;
  end

  `SETUP_VCD_DUMP(fetch_sequential_tb)

  `WAVEDROM_BEGIN("fetch_pc_timing", "RV32I", "fetch_sequential_tb.clk", 0, 6,
                  "Fetch stage: STATE__START masks initial imem lag and pc_prev aligns PC with synchronous memory", 4)
    `WD_CLK("clk")
    `WD_SPACER
    `WD_ENUM("cur_state", "fetch_sequential_tb.uut.core.u_fetch_stage.cur_state",
             "{ \"0\": \"START\", \"1\": \"SEND_TO_DECODE\", \"2\": \"STALL\" }")
    `WD_SPACER
    `WD_GROUP_BEGIN("PC")
      `WD_HEX("pc_next", "fetch_sequential_tb.uut.core.u_fetch_stage.pc_next", 3)
      `WD_HEX("pc_cur", "fetch_sequential_tb.uut.core.u_fetch_stage.pc_cur", 3)
      `WD_HEX("pc_prev", "fetch_sequential_tb.uut.core.u_fetch_stage.pc_prev", 3)
    `WD_GROUP_END
    `WD_SPACER
    `WD_HEX_NODE("imem address", "fetch_sequential_tb.uut.core.u_fetch_stage.imem__address", 3, "a......")
    `WD_INSTR_NODE("imem data", "fetch_sequential_tb.uut.core.u_fetch_stage.imem__data", ".b.....")
    `WD_SPACER
    `WD_GROUP_BEGIN("if_to_id")
      `WD_HEX("pc_cur", "fetch_sequential_tb.uut.core.u_fetch_stage.pc_prev", 3)
      `WD_INSTR_NODE("instruction", "fetch_sequential_tb.uut.core.u_fetch_stage.instr", ".c.....")
    `WD_GROUP_END
    `WD_SPACER
    `WD_INSTR_NODE("IF/ID register", "fetch_sequential_tb.uut.core.u_decode_stage.instruction", "..d....")
    `WD_EDGE("a~>b 1-cycle sync lag")
    `WD_EDGE("c~>d latched")
  `WAVEDROM_END

endmodule
