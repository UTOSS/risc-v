// Publishes every register-file write to x1..x31.

class register_write_monitor extends uvm_monitor;
  `uvm_component_utils(register_write_monitor)
  virtual core_uvm_if vif;
  uvm_analysis_port #(register_write_t) ap;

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
    register_write_t event_item;
    forever begin
      @(negedge vif.clk);
      #1ps;
      if (!vif.reset && vif.reg_write && vif.reg_addr != 0) begin
        event_item.rd = vif.reg_addr;
        event_item.data = vif.reg_data;
        ap.write(event_item);
      end
    end
  endtask
endclass
