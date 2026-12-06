// Sends one prepared core_program_item to the driver.

class core_program_sequence extends uvm_sequence #(core_program_item);
  `uvm_object_utils(core_program_sequence)
  core_program_item program_item;

  function new(string name = "core_program_sequence");
    super.new(name);
  endfunction

  task body();
    start_item(program_item);
    finish_item(program_item);
  endtask
endclass
