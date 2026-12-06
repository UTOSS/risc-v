`timescale 1ns/1ps

// CSR bench: runs CSR instructions one at a time on the full core through a
// resident executive program (see csr_executive.svh), checked against the
// generated register model (csr_ral_pkg).
package csr_uvm_pkg;
  import uvm_pkg::*;
  import core_uvm_pkg::*;
  import csr_ral_pkg::*;
  `include "uvm_macros.svh"

  // Transport
  `include "csr_item.svh"
  `include "csr_executive.svh"
  `include "csr_executive_driver.svh"
  `include "csr_monitor.svh"

  // Register layer
  `include "csr_reg_adapter.svh"
  `include "csr_trap_predictor.svh"

  `include "csr_env.svh"

  // Sequences and tests
  `include "csr_base_seq.svh"
  `include "csr_smoke_seq.svh"
  `include "csr_directed_seq.svh"
  `include "csr_ecall_seq.svh"
  `include "csr_tests.svh"
  `include "csr_hazard_tests.svh"
endpackage
