// Passive monitor for the CSR executive. It watches the mailbox words (not
// the driver) and publishes one csr_item per completed access, whoever
// started it: the RAL frontdoor, a raw-instruction sequence, or anything
// else. The register predictor subscribes to it.
//
// An access is complete when the command word goes from non-zero back to 0.
// The executive stores rd before it clears the command, so the result words
// are already valid at that point.
//
// Timing: the monitor samples 1ps after each negedge; the driver notices the
// same acknowledge 2ps after it (see csr_executive_driver::wait_for_word).
// The prediction therefore lands before the sequence continues.

class csr_monitor extends uvm_monitor;
  `uvm_component_utils(csr_monitor)
  virtual core_uvm_if vif;
  uvm_analysis_port #(csr_item) ap;

  function new(string name, uvm_component parent);
    super.new(name, parent);
    ap = new("ap", this);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual core_uvm_if)::get(this, "", "core_vif", vif))
      `uvm_fatal("NOVIF", "core_uvm_if was not configured")
  endfunction

  task run_phase(uvm_phase phase);
    bit busy = 0;
    forever begin
      @(negedge vif.clk);
      #1ps;
      if (vif.reset) begin
        busy = 0;
      end else if (vif.csr_mbox_cmd != 0) begin
        busy = 1;
      end else if (busy) begin
        busy = 0;
        publish();
      end
    end
  endtask

  protected function void publish();
    csr_item it = csr_item::decode(vif.csr_slot, vif.csr_mbox_wdata);
    it.rdata = vif.csr_mbox_rdata;
    it.trapped = vif.csr_mbox_trap != 0;
    it.trap_cause = vif.csr_mbox_cause;
    `uvm_info("CSR_MON", it.convert2string(), UVM_HIGH)
    ap.write(it);
  endfunction
endclass
