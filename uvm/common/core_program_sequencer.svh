class core_program_sequencer extends uvm_sequencer #(core_program_item);
  `uvm_component_utils(core_program_sequencer)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
endclass
