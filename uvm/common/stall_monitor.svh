// Publishes every cycle in which the hazard unit stalls fetch or decode.
// The scoreboard checks that the two controls agree and, for programs that
// expect hazards, that stalls happened at all.

class stall_monitor extends uvm_monitor;
  `uvm_component_utils(stall_monitor)
  virtual core_uvm_if vif;
  uvm_analysis_port #(stall_event_t) ap;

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
    stall_event_t event_item;
    forever begin
      @(negedge vif.clk);
      #1ps;
      if (!vif.reset && (vif.stall_f || vif.stall_d)) begin
        event_item.stall_f = vif.stall_f;
        event_item.stall_d = vif.stall_d;
        ap.write(event_item);
      end
    end
  endtask
endclass
