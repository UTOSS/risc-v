`timescale 1ns/1ps

// CSR bench: runs CSR instructions one at a time on the full core through a
// resident executive program (see csr_executive.svh).
package csr_uvm_pkg;
  import uvm_pkg::*;
  import core_uvm_pkg::*;
  `include "uvm_macros.svh"

  `include "csr_item.svh"
  `include "csr_executive.svh"
  `include "csr_executive_driver.svh"
  `include "csr_env.svh"
  `include "csr_base_seq.svh"
  `include "csr_smoke_seq.svh"
  `include "csr_tests.svh"
endpackage
