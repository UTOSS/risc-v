// Directed CSR checks, checked against the register model.
//
// Covers every CSR operation with fixed operands (the cases of the former
// PyUVM CSR test, also run back to back by csr_back_to_back_test) plus the RAL
// write/read API on every writable CSR. Every step checks the old value
// returned in rd, then the new value with mirror(UVM_CHECK).

class csr_directed_seq extends csr_base_seq;
  `uvm_object_utils(csr_directed_seq)

  localparam bit [11:0] UNIMPLEMENTED = 'h7C0;
  localparam bit [31:0] PATTERN = 'h1357_9BDF;

  function new(string name = "csr_directed_seq");
    super.new(name);
  endfunction

  task body();
    instruction_forms();
    write_masks();
    read_only_and_unimplemented();
    ral_api();
  endtask

  // Register and immediate forms, and the rs1 = x0 / immediate = 0 rules.
  task instruction_forms();
    check_op(CSR_RW, CSR_MSCRATCH, PATTERN);
    check_op(CSR_RS, CSR_MSCRATCH, 'h0000_000F);
    check_op(CSR_RC, CSR_MSCRATCH, 'h0000_0003);
    check_op(CSR_RS, CSR_MSCRATCH, 0, .rs1_is_x0(1));   // read only, no write
    check_op(CSR_RC, CSR_MSCRATCH, 0, .rs1_is_x0(1));   // read only, no write
    check_op(CSR_RWI, CSR_MSCRATCH, 0);                 // still writes (zero)
    check_op(CSR_RSI, CSR_MSCRATCH, 4);
    check_op(CSR_RCI, CSR_MSCRATCH, 2);
    check_op(CSR_RSI, CSR_MSCRATCH, 0);                 // immediate 0: no write
  endtask

  // WARL fields: only the writable bits change.
  task write_masks();
    check_op(CSR_RW, CSR_MTVEC, PATTERN);               // BASE takes [31:2], MODE stays 0
    check_op(CSR_RS, CSR_MTVEC, 'h0000_0001);           // setting MODE has no effect
    check_op(CSR_RW, CSR_MTVEC, csr_executive::HANDLER);  // restore the trap handler
    check_op(CSR_RW, CSR_MEPC, PATTERN);                // bit 0 stays 0
    check_op(CSR_RW, CSR_MCAUSE, PATTERN);              // only [31] and [4:0] stored
  endtask

  // Under the current policy (no illegal-instruction traps yet), writes to
  // read-only and unimplemented CSRs are ignored and unimplemented CSRs read 0.
  task read_only_and_unimplemented();
    check_op(CSR_RW, CSR_MHARTID, PATTERN);
    check_op(CSR_RS, CSR_MHARTID, 'h0000_000F);
    check_op(CSR_RW, UNIMPLEMENTED, PATTERN);
    check_op(CSR_RS, UNIMPLEMENTED, 'h0000_000F);
  endtask

  // The RAL API, as other sequences use it: write, then read and compare.
  task ral_api();
    uvm_reg regs[$];
    uvm_status_e status;
    uvm_reg_data_t value;
    model.get_registers(regs);
    foreach (regs[i]) begin
      if (regs[i].get_rights() == "RO") continue;
      if (regs[i] == model.mtvec) continue;   // moving mtvec would move the trap handler
      regs[i].write(status, 'hA5A5_5A5A, .parent(this));
      regs[i].read(status, value, .parent(this));   // checked by the predictor (check_on_read)
      if (value != regs[i].get_mirrored_value())
        `uvm_error("CSR_RAL", $sformatf("%s read %08h, mirror %08h", regs[i].get_name(), value,
                                        regs[i].get_mirrored_value()))
    end
  endtask
endclass
