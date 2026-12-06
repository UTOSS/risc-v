// Publishes every data-memory store.

class memory_write_monitor extends uvm_monitor;
  `uvm_component_utils(memory_write_monitor)
  virtual core_uvm_if vif;
  uvm_analysis_port #(memory_write_t) ap;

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
    memory_write_t event_item;
    forever begin
      @(negedge vif.clk);
      #1ps;
      if (!vif.reset && vif.dmem_write_enable != 0) begin
        event_item.address = vif.dmem_address;
        event_item.mask = vif.dmem_write_enable;
        event_item.data = vif.dmem_write_data;
        ap.write(event_item);
      end
    end
  endtask
endclass
