// Hardware side effects of a trap: ECALL writes mepc and mcause without a
// CSR instruction. The trap monitor sees those writes and csr_trap_predictor
// updates the model, so mirror(UVM_CHECK) must still pass afterwards.

class csr_ecall_seq extends csr_base_seq;
  `uvm_object_utils(csr_ecall_seq)

  localparam bit [31:0] CAUSE_ECALL_M = 11;   // environment call from M-mode

  function new(string name = "csr_ecall_seq");
    super.new(name);
  endfunction

  task body();
    csr_item it;
    uvm_status_e status;

    // Give mepc/mcause values the trap must overwrite.
    model.mepc.write(status, 'h0000_0FF0, .parent(this));
    model.mcause.write(status, 'h8000_001F, .parent(this));

    run_raw(rv32_encoder::ECALL, it, .expect_trap(1));
    if (it.trap_cause != CAUSE_ECALL_M)
      `uvm_error("CSR_ECALL", $sformatf("handler saw mcause %0d, expected %0d", it.trap_cause, CAUSE_ECALL_M))

    // The predicted values must be the ECALL address (the slot) and cause 11.
    if (model.mepc.get_mirrored_value() != csr_executive::SLOT)
      `uvm_error("CSR_ECALL", $sformatf("predicted mepc %08h, expected %08h",
                                        model.mepc.get_mirrored_value(), csr_executive::SLOT))
    if (model.mcause.get_mirrored_value() != CAUSE_ECALL_M)
      `uvm_error("CSR_ECALL", $sformatf("predicted mcause %08h, expected %0d",
                                        model.mcause.get_mirrored_value(), CAUSE_ECALL_M))
    check_read(CSR_MEPC);
    check_read(CSR_MCAUSE);

    // The executive keeps working after a trap.
    check_op(CSR_RW, CSR_MSCRATCH, 'h600D_CAFE);
  endtask
endclass
