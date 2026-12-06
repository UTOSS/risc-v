// Loads a program into memory under reset, seeds the register file, releases
// reset, then runs until the completion write (plus drain cycles) or a timeout.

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
      load_program(item);
      ap.write(item);
      run_until_complete(item);
      #1ns;
      seq_item_port.item_done();
    end
  endtask

  // Hold reset, copy the image into memory (unused words become NOPs), wait
  // 8 cycles, release reset, then seed x1..x31.
  protected task load_program(core_program_item item);
    @(negedge vif.clk);
    vif.reset <= 1'b1;
    for (int i = 0; i < 1024; i++)
      vif.mem_words[i] <= item.word_valid[i] ? item.words[i] : rv32_encoder::NOP;
    for (int i = 0; i < 32; i++)
      vif.rf_seed[i] <= item.seed_valid[i] ? item.seed_regs[i] : 32'b0;
    vif.mem_load <= 1'b1;
    vif.rf_load <= 1'b0;
    @(negedge vif.clk);
    #1ps;
    vif.mem_load <= 1'b0;
    repeat (8) @(posedge vif.clk);
    @(negedge vif.clk);
    #1ps;
    vif.reset <= 1'b0;
    vif.rf_load <= 1'b1;
    @(negedge vif.clk);
    #1ps;
    vif.rf_load <= 1'b0;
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
