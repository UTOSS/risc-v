// Proves the executive transport works: many accesses in one run, with
// values that persist between them (a reset between accesses would clear
// them). Expected values are written out by hand, independent of the
// register model, from the RTL masks in src/ext/zicsr/csr_data.sv.

class csr_smoke_seq extends csr_base_seq;
  `uvm_object_utils(csr_smoke_seq)

  localparam bit [11:0] MSCRATCH = CSR_MSCRATCH;
  localparam bit [11:0] MTVEC = CSR_MTVEC;
  localparam bit [11:0] MEPC = CSR_MEPC;
  localparam bit [11:0] MCAUSE = CSR_MCAUSE;
  localparam bit [11:0] MHARTID = CSR_MHARTID;
  localparam bit [11:0] UNIMPLEMENTED = 'h7C0;

  function new(string name = "csr_smoke_seq");
    super.new(name);
  endfunction

  task body();
    // Register forms on mscratch (all bits writable); each step reads back
    // the value left by the one before.
    expect_read(MSCRATCH, 0);
    expect_op(CSR_RW, MSCRATCH, 'hDEAD_BEEF, 0);
    expect_read(MSCRATCH, 'hDEAD_BEEF);
    expect_op(CSR_RS, MSCRATCH, 'h0000_00F0, 'hDEAD_BEEF);
    expect_read(MSCRATCH, 'hDEAD_BEFF);
    expect_op(CSR_RC, MSCRATCH, 'hFFFF_0000, 'hDEAD_BEFF);
    expect_read(MSCRATCH, 'h0000_BEFF);

    // Immediate forms
    expect_op(CSR_RWI, MSCRATCH, 5, 'h0000_BEFF);
    expect_op(CSR_RSI, MSCRATCH, 'h18, 5);
    expect_op(CSR_RCI, MSCRATCH, 1, 'h1D);
    expect_read(MSCRATCH, 'h1C);

    // Write masks (WARL behaviour)
    expect_op(CSR_RW, MEPC, 'h1234_5677, 0);
    expect_read(MEPC, 'h1234_5676);
    expect_op(CSR_RW, MCAUSE, 'hFFFF_FFFF, 0);
    expect_read(MCAUSE, 'h8000_001F);
    expect_op(CSR_RW, MTVEC, 'h0000_0203, csr_executive::HANDLER);
    expect_read(MTVEC, 'h0000_0200);
    expect_op(CSR_RW, MTVEC, csr_executive::HANDLER, 'h0000_0200);   // restore the handler

    // Read-only and unimplemented CSRs: writes are ignored, reads give 0
    expect_op(CSR_RW, MHARTID, 'hFFFF_FFFF, 0);
    expect_read(MHARTID, 0);
    expect_op(CSR_RW, UNIMPLEMENTED, 'h1234, 0);
    expect_read(UNIMPLEMENTED, 0);

    // mscratch kept its value through all of the above
    expect_read(MSCRATCH, 'h1C);
  endtask
endclass
