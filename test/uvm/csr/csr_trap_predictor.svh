// Updates the register model for CSR writes that hardware makes on its own
// (not through a CSR instruction), such as mepc and mcause on trap entry.
//
// It subscribes to the trap monitor. Predictions use UVM_PREDICT_WRITE so
// each field's access policy applies, as for a software write (for example,
// mepc bit 0 stays zero).
//
// This is the one place to extend for future privileged features: mstatus
// MIE/MPIE/MPP on trap entry and mret, mtval, interrupts.

class csr_trap_predictor extends uvm_subscriber #(trap_event_t);
  `uvm_component_utils(csr_trap_predictor)
  csr_reg_block regmodel;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function void write(trap_event_t t);
    if (regmodel == null)
      `uvm_fatal("CSR_TRAP_PRED", "regmodel handle not set")
    if (t.epc_enable) predict(regmodel.mepc, t.epc);
    if (t.cause_enable) predict(regmodel.mcause, t.cause);
  endfunction

  protected function void predict(uvm_reg rg, bit [31:0] value);
    if (!rg.predict(value, .kind(UVM_PREDICT_WRITE)))
      `uvm_error("CSR_TRAP_PRED", $sformatf("could not predict %s", rg.get_name()))
    `uvm_info("CSR_TRAP_PRED", $sformatf("hardware wrote %s = %08h", rg.get_name(), value), UVM_HIGH)
  endfunction
endclass
