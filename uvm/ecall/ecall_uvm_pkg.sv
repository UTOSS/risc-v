`timescale 1ns/1ps

// Full-core ECALL bench: trap entry, relocated handler, wrong-path flush and
// a non-ECALL SYSTEM instruction.
package ecall_uvm_pkg;
  import uvm_pkg::*;
  import core_uvm_pkg::*;
  `include "uvm_macros.svh"

  `include "ecall_scoreboard.svh"
  `include "ecall_env.svh"
  `include "ecall_program_factory.svh"
  `include "ecall_tests.svh"
endpackage
