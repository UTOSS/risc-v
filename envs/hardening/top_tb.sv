/* verilator lint_off TIMESCALEMOD */
`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "test/sv/utils.svh"

// End-to-end hardening testbench exercising envs/hardening/top.sv + memory_map.sv against
// OpenRAM's behavioral Verilog model (sram_1rw1r_32_128_8_freepdk45.v) instead of the
// synthesis blackbox stub or envs/simulation/memory.sv.
module top_tb;

  localparam int MEM_SIZE = 128;
  localparam int MAX_CYCLES = 200;

  localparam bit [31:0] WORD0_INSTR   = 32'h123452b7; // lui  t0, 0x12345
  localparam bit [31:0] EXP_DATA_WORD = 32'hbeefaa78; // after SW + SB + SH
  localparam bit [31:0] EXP_SMC_REG   = 32'd42;       // written via Port 0, fetched via Port 1
  localparam bit [31:0] EXP_GPIO_OUT  = 32'hbeefaaa2; // EXP_DATA_WORD + EXP_SMC_REG

  logic        clk;
  logic        reset;
  wire  [31:0] gpio_out;

  top
    #( .MEM_SIZE  ( MEM_SIZE    )
    , .BOOT_ADDR ( addr_t'(0)  )
    )
    uut
    ( .clk      ( clk      )
    , .reset    ( reset    )
    , .gpio_out ( gpio_out )
    );

  // 10 ns period (5 ns half-period > OpenRAM DELAY=3 ns so negedge dout settles before posedge)
  initial begin
    clk = 1'b0;
    forever #5 clk = ~clk;
  end

  `SETUP_VCD_DUMP(top_tb)

  initial begin
    int i;
    int cycle;
    int done_seen;

    // Initialize entire 128-word SRAM to NOPs so prefetches never hit X
    for (i = 0; i < MEM_SIZE; i = i + 1) begin
      uut.u_memory_map.u_sram.mem[i] = 32'h00000013;
    end

    // 1. Word store & load at 0x100 (word 64): write 0x12345678 via Port 0, read back via Port 0
    uut.u_memory_map.u_sram.mem[0]  = WORD0_INSTR;  // 0x00: lui  t0, 0x12345
    uut.u_memory_map.u_sram.mem[1]  = 32'h67828293; // 0x04: addi t0, t0, 0x678
    uut.u_memory_map.u_sram.mem[2]  = 32'h10502023; // 0x08: sw   t0, 0x100(zero)
    uut.u_memory_map.u_sram.mem[3]  = 32'h10002303; // 0x0c: lw   t1, 0x100(zero)

    // 2. Byte-masked (SB) and halfword-masked (SH) stores on word 64 -> 0xBEEFAA78
    uut.u_memory_map.u_sram.mem[4]  = 32'h0aa00393; // 0x10: addi t2, zero, 0xAA
    uut.u_memory_map.u_sram.mem[5]  = 32'h107000a3; // 0x14: sb   t2, 0x101(zero)
    uut.u_memory_map.u_sram.mem[6]  = 32'h0000ce37; // 0x18: lui  t3, 0xc
    uut.u_memory_map.u_sram.mem[7]  = 32'heefe0e13; // 0x1c: addi t3, t3, -273 (0xBEEF)
    uut.u_memory_map.u_sram.mem[8]  = 32'h11c01123; // 0x20: sh   t3, 0x102(zero)
    uut.u_memory_map.u_sram.mem[9]  = 32'h10002403; // 0x24: lw   s0, 0x100(zero)

    // 3. Unified memory check: write instructions via Port 0 to 0x80..0x84, execute via Port 1
    uut.u_memory_map.u_sram.mem[10] = 32'h02a00f37; // 0x28: lui  t5, 0x02a00
    uut.u_memory_map.u_sram.mem[11] = 32'h493f0f13; // 0x2c: addi t5, t5, 0x493 (addi s1, zero, 42)
    uut.u_memory_map.u_sram.mem[12] = 32'h09e02023; // 0x30: sw   t5, 0x80(zero)
    uut.u_memory_map.u_sram.mem[13] = 32'h00008fb7; // 0x34: lui  t6, 0x00008
    uut.u_memory_map.u_sram.mem[14] = 32'h067f8f93; // 0x38: addi t6, t6, 0x067 (jalr zero, 0(ra))
    uut.u_memory_map.u_sram.mem[15] = 32'h09f02223; // 0x3c: sw   t6, 0x84(zero)
    uut.u_memory_map.u_sram.mem[16] = 32'h080000e7; // 0x40: jalr ra, 0x80(zero)

    // 4. GPIO store at 0x10000000 (aliases word 0 in d_offset[8:2] if csb0=is_gpio fails)
    uut.u_memory_map.u_sram.mem[17] = 32'h10000eb7; // 0x44: lui  t4, 0x10000
    uut.u_memory_map.u_sram.mem[18] = 32'h00940933; // 0x48: add  s2, s0, s1
    uut.u_memory_map.u_sram.mem[19] = 32'h012ea023; // 0x4c: sw   s2, 0(t4)
    uut.u_memory_map.u_sram.mem[20] = 32'h00000063; // 0x50: beq  zero, zero, 0 (done)

    reset = 1'b1;
    repeat (2) @(posedge clk);
    #1;
    reset = 1'b0;

    done_seen = 0;
    for (cycle = 0; cycle < MAX_CYCLES; cycle = cycle + 1) begin
      @(posedge clk);
      #1;
      if (gpio_out == EXP_GPIO_OUT) begin
        done_seen = done_seen + 1;
        if (done_seen >= 3) begin
          break;
        end
      end
    end

    $display("[HARDENING SRAM TB] finished in %0d cycles: gpio_out=0x%08h mem[64]=0x%08h s1=%0d"
      , cycle
      , gpio_out
      , uut.u_memory_map.u_sram.mem[64]
      , uut.core.u_decode_stage.RegFile.RFMem[9]
      );

    // Verify full-word store/load, byte/halfword write masks, unified Port0->Port1 fetch, and GPIO
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[6], 32'h12345678)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[8], EXP_DATA_WORD)
    `assert_equal(uut.u_memory_map.u_sram.mem[64],          EXP_DATA_WORD)
    `assert_equal(uut.core.u_decode_stage.RegFile.RFMem[9], EXP_SMC_REG)
    `assert_equal(gpio_out,                                 EXP_GPIO_OUT)
    `assert_equal(uut.u_memory_map.u_sram.mem[0],           WORD0_INSTR)

    $display("[HARDENING SRAM TB] PASS");
    $finish;
  end

endmodule
