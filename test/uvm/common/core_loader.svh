// Boots the core with a program: hold reset, copy the image into memory
// (unused words become NOPs), wait 8 cycles, release reset, then seed x1..x31.
// Used by every full-core driver.

class core_loader;
  static task load(virtual core_uvm_if vif, core_program_item item);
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
endclass
