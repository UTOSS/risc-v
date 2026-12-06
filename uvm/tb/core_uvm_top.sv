`timescale 1ns/1ps

// Top module for every full-core UVM bench. It instantiates the `top`
// simulation wrapper, connects core_uvm_if to internal signals, and performs
// the testbench's direct writes into memory and the register file.
// Select a test with +UVM_TESTNAME=<name>.
module core_uvm_top;
  import uvm_pkg::*;
  import core_uvm_pkg::*;
  import ecall_uvm_pkg::*;   // registers the ECALL tests with the factory
  import csr_uvm_pkg::*;     // registers the CSR tests with the factory

  logic clk = 1'b0;
  always #5ns clk = ~clk;

  core_uvm_if core_bus(clk);
  top core_dut (.clk(clk), .reset(core_bus.reset));

  // Register-file write port
  assign core_bus.reg_write = core_dut.core.u_decode_stage.RegFile.regWrite;
  assign core_bus.reg_addr = core_dut.core.u_decode_stage.RegFile.Addr3;
  assign core_bus.reg_data = core_dut.core.u_decode_stage.RegFile.dataIn;

  // Data-memory write port
  assign core_bus.dmem_address = core_dut.d_bus.address;
  assign core_bus.dmem_write_enable = core_dut.d_bus.write_enable;
  assign core_bus.dmem_write_data = core_dut.d_bus.write_data;

  // Trap-related CSR hardware ports and PC redirect
  assign core_bus.mepc_write_enable = core_dut.core.mepc_hw_request.write_enable;
  assign core_bus.mepc_write_data = core_dut.core.mepc_hw_request.write_data;
  assign core_bus.mcause_write_enable = core_dut.core.mcause_hw_request.write_enable;
  assign core_bus.mcause_write_data = core_dut.core.mcause_hw_request.write_data;
  assign core_bus.pc_src = core_dut.core.u_execute_stage.pc_src;
  assign core_bus.mtvec_read_data = core_dut.core.mtvec_hw_request.read_data;
  assign core_bus.pc_next = core_dut.core.u_fetch_stage.pc_next;

  // Hazard-unit stall controls
  assign core_bus.stall_f = core_dut.core.u_hazard_unit.stall_f;
  assign core_bus.stall_d = core_dut.core.u_hazard_unit.stall_d;

  assign core_bus.sentinel = core_dut.u_memory.M['h300 / 4];

  // Direct writes into memory and the register file, requested by drivers
  always @(negedge clk) begin
    if (core_bus.mem_load)
      for (int i = 0; i < 1024; i++) core_dut.u_memory.M[i] = core_bus.mem_words[i];
    if (core_bus.rf_load)
      for (int i = 1; i < 32; i++) core_dut.core.u_decode_stage.RegFile.RFMem[i] = core_bus.rf_seed[i];
    if (core_bus.poke_en)
      core_dut.u_memory.M[core_bus.poke_index] = core_bus.poke_data;
  end
  assign core_bus.peek_data = core_dut.u_memory.M[core_bus.peek_index];

  // CSR executive mailbox, observed by the passive CSR monitor
  assign core_bus.csr_slot = core_dut.u_memory.M[csr_executive::SLOT / 4];
  assign core_bus.csr_mbox_cmd = core_dut.u_memory.M[csr_executive::MBOX_CMD / 4];
  assign core_bus.csr_mbox_wdata = core_dut.u_memory.M[csr_executive::MBOX_WDATA / 4];
  assign core_bus.csr_mbox_rdata = core_dut.u_memory.M[csr_executive::MBOX_RDATA / 4];
  assign core_bus.csr_mbox_trap = core_dut.u_memory.M[csr_executive::MBOX_TRAP / 4];
  assign core_bus.csr_mbox_cause = core_dut.u_memory.M[csr_executive::MBOX_CAUSE / 4];

  initial begin
    core_bus.reset = 1'b1;
    core_bus.mem_load = 1'b0;
    core_bus.rf_load = 1'b0;
    core_bus.poke_en = 1'b0;
    core_bus.peek_index = '0;
    uvm_config_db#(virtual core_uvm_if)::set(null, "*", "core_vif", core_bus);
    run_test();
  end
endmodule
