// Proves the executive works: many accesses in one run, with values that
// persist between them (a reset between accesses would clear them).
// Expected values follow the RTL masks in src/ext/zicsr/csr_data.sv.

class csr_smoke_seq extends csr_base_seq;
  `uvm_object_utils(csr_smoke_seq)

  localparam bit [11:0] MSCRATCH = 'h340;
  localparam bit [11:0] MTVEC = 'h305;
  localparam bit [11:0] MEPC = 'h341;
  localparam bit [11:0] MCAUSE = 'h342;
  localparam bit [11:0] MHARTID = 'hF14;
  localparam bit [11:0] UNIMPLEMENTED = 'h7C0;

  function new(string name = "csr_smoke_seq");
    super.new(name);
  endfunction

  task body();
    // Register forms on mscratch (all bits writable); each step reads back
    // the value left by the one before.
    check_read(MSCRATCH, 0);
    check_op(CSR_RW, MSCRATCH, 'hDEAD_BEEF, 0);
    check_read(MSCRATCH, 'hDEAD_BEEF);
    check_op(CSR_RS, MSCRATCH, 'h0000_00F0, 'hDEAD_BEEF);
    check_read(MSCRATCH, 'hDEAD_BEFF);
    check_op(CSR_RC, MSCRATCH, 'hFFFF_0000, 'hDEAD_BEFF);
    check_read(MSCRATCH, 'h0000_BEFF);

    // Immediate forms
    check_op(CSR_RWI, MSCRATCH, 5, 'h0000_BEFF);
    check_op(CSR_RSI, MSCRATCH, 'h18, 5);
    check_op(CSR_RCI, MSCRATCH, 1, 'h1D);
    check_read(MSCRATCH, 'h1C);

    // Write masks (WARL behaviour)
    check_op(CSR_RW, MEPC, 'h1234_5677, 0);
    check_read(MEPC, 'h1234_5676);
    check_op(CSR_RW, MCAUSE, 'hFFFF_FFFF, 0);
    check_read(MCAUSE, 'h8000_001F);
    check_op(CSR_RW, MTVEC, 'h0000_0203, csr_executive::HANDLER);
    check_read(MTVEC, 'h0000_0200);
    check_op(CSR_RW, MTVEC, csr_executive::HANDLER, 'h0000_0200);   // restore the handler

    // Read-only and unimplemented CSRs: writes are ignored, reads give 0
    check_op(CSR_RW, MHARTID, 'hFFFF_FFFF, 0);
    check_read(MHARTID, 0);
    check_op(CSR_RW, UNIMPLEMENTED, 'h1234, 0);
    check_read(UNIMPLEMENTED, 0);

    // mscratch kept its value through all of the above
    check_read(MSCRATCH, 'h1C);
  endtask
endclass
