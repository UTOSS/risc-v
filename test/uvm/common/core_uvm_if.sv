`timescale 1ns/1ps

// Signals the full-core UVM benches drive into, and sample from, the `top`
// simulation wrapper. core_uvm_top connects every observed signal by
// hierarchical reference, so this file is the only place the testbench
// lists what it can see inside the core.
interface core_uvm_if(input logic clk);
  // Driven by the testbench
  logic reset;
  logic mem_load;                 // copy mem_words into memory at the next negedge
  logic rf_load;                  // copy rf_seed into the register file at the next negedge
  logic [31:0] mem_words [0:1023];
  logic [31:0] rf_seed [0:31];

  // Single-word memory access while the core runs (used by the CSR
  // executive mailbox). poke_* writes one word at the next negedge;
  // peek_data shows memory word peek_index combinationally.
  logic poke_en;
  logic [9:0] poke_index;
  logic [31:0] poke_data;
  logic [9:0] peek_index;
  logic [31:0] peek_data;

  // Read-only view of the CSR executive's slot and mailbox words, for the
  // passive CSR monitor (see test/uvm/csr/csr_executive.svh for the layout).
  logic [31:0] csr_slot;
  logic [31:0] csr_mbox_cmd;
  logic [31:0] csr_mbox_wdata;
  logic [31:0] csr_mbox_rdata;
  logic [31:0] csr_mbox_trap;
  logic [31:0] csr_mbox_cause;

  // Register-file write port
  logic reg_write;
  logic [4:0] reg_addr;
  logic [31:0] reg_data;

  // Data-memory write port
  logic [31:0] dmem_address;
  logic [3:0] dmem_write_enable;
  logic [31:0] dmem_write_data;

  // Trap-related CSR hardware ports and PC redirect
  logic mepc_write_enable;
  logic [31:0] mepc_write_data;
  logic mcause_write_enable;
  logic [31:0] mcause_write_data;
  logic [1:0] pc_src;
  logic [31:0] mtvec_read_data;
  logic [31:0] pc_next;

  // Hazard-unit stall controls for the fetch and decode stages
  logic stall_f;
  logic stall_d;

  // Memory word at 0x300, used to detect stores on a squashed (wrong) path
  logic [31:0] sentinel;
endinterface
