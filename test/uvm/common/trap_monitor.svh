// Publishes trap-related activity: hardware writes to mepc/mcause and
// redirects to mtvec (pc_src == 2).

class trap_monitor extends uvm_monitor;
  `uvm_component_utils(trap_monitor)
  virtual core_uvm_if vif;
  uvm_analysis_port #(trap_event_t) ap;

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
    trap_event_t event_item;
    forever begin
      @(negedge vif.clk);
      #1ps;
      if (!vif.reset && (vif.mepc_write_enable || vif.mcause_write_enable || vif.pc_src == 2)) begin
        event_item.epc_enable = vif.mepc_write_enable;
        event_item.epc = vif.mepc_write_data;
        event_item.cause_enable = vif.mcause_write_enable;
        event_item.cause = vif.mcause_write_data;
        event_item.pc_src = vif.pc_src;
        event_item.mtvec = vif.mtvec_read_data;
        event_item.pc_next = vif.pc_next;
        ap.write(event_item);
      end
    end
  endtask
endclass
