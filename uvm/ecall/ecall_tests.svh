// ECALL tests. Each one picks a scenario from ecall_program_factory.

class ecall_test_base extends uvm_test;
  `uvm_component_utils(ecall_test_base)
  core_program_env env;
  virtual core_uvm_if vif;
  int unsigned mode = ecall_program_factory::MODE_TRAP;
  int unsigned padding = 8;
  bit [31:0] handler = 'h100;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual core_uvm_if)::get(this, "", "core_vif", vif))
      `uvm_fatal("NOVIF", "core_uvm_if was not configured")
    env = core_program_env::type_id::create("env", this);
  endfunction

  task run_phase(uvm_phase phase);
    core_program_item item;
    core_program_sequence seq;
    phase.raise_objection(this);
    vif.reset = 1'b1;
    repeat (2) @(posedge vif.clk);
    item = ecall_program_factory::create(mode, padding, handler);
    `uvm_info("ECALL_TEST", $sformatf("mode=%0d site=%08h handler=%08h", mode, item.ecall_pc, handler), UVM_LOW)
    seq = core_program_sequence::type_id::create("program_sequence");
    seq.program_item = item;
    seq.start(env.sequencer);
    phase.drop_objection(this);
  endtask
endclass

class ecall_smoke_test extends ecall_test_base;
  `uvm_component_utils(ecall_smoke_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
endclass

class ecall_relocated_test extends ecall_test_base;
  `uvm_component_utils(ecall_relocated_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
    padding = 13;
    handler = 'h180;
  endfunction
endclass

class ecall_wrong_path_test extends ecall_test_base;
  `uvm_component_utils(ecall_wrong_path_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
    mode = ecall_program_factory::MODE_WRONG_PATH;
  endfunction
endclass

class ecall_decode_negative_test extends ecall_test_base;
  `uvm_component_utils(ecall_decode_negative_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
    mode = ecall_program_factory::MODE_DECODE_NEGATIVE;
  endfunction
endclass
