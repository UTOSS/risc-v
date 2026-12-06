// Boots the core with each program (see core_loader), then runs until the
// completion write (plus drain cycles) or a timeout.

class core_program_driver extends uvm_driver #(core_program_item);
  `uvm_component_utils(core_program_driver)
  virtual core_uvm_if vif;
  uvm_analysis_port #(core_program_item) ap;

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
    core_program_item item;
    forever begin
      seq_item_port.get_next_item(item);
      core_loader::load(vif, item);
      ap.write(item);
      run_until_complete(item);
      #1ns;
      seq_item_port.item_done();
    end
  endtask

  protected task run_until_complete(core_program_item item);
    int remaining = -1;
    for (int cycle = 0; cycle < item.timeout_cycles + item.drain_cycles; cycle++) begin
      @(negedge vif.clk);
      #1ps;
      item.elapsed_cycles = cycle + 1;
      if (remaining >= 0) begin
        remaining--;
        if (remaining == 0) break;
      end else if (vif.reg_write && vif.reg_addr == item.completion_rd &&
                   vif.reg_data == item.completion_data) begin
        item.completed = 1'b1;
        remaining = item.drain_cycles;
      end else if (cycle + 1 >= item.timeout_cycles) begin
        break;
      end
    end
  endtask
endclass
