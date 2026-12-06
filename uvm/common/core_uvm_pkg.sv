`timescale 1ns/1ps

// Reusable full-core UVM components: program item, sequencer, driver,
// monitors, program scoreboard and env, and instruction encoders. Bench-specific packages (ecall, csr)
// import this one.
package core_uvm_pkg;
  import uvm_pkg::*;
  `include "uvm_macros.svh"

  `include "core_types.svh"
  `include "rv32_encoder.svh"
  `include "core_program_item.svh"
  `include "core_loader.svh"
  `include "core_program_sequencer.svh"
  `include "core_program_sequence.svh"
  `include "core_program_driver.svh"
  `include "register_write_monitor.svh"
  `include "memory_write_monitor.svh"
  `include "trap_monitor.svh"
  `include "stall_monitor.svh"
  `include "core_program_scoreboard.svh"
  `include "core_program_env.svh"
endpackage
