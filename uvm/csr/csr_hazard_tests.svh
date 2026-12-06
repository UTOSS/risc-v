// Pipeline hazard tests for CSR instructions. These run whole programs
// (core_program_env) instead of single executive accesses, because hazards
// only appear when dependent instructions run back to back.
//
// csr_read_use_test: a CSR read whose result is used by the very next
// instruction, through both forwarding paths (rs1 and rs2). Regression test
// for a bug where the MEM stage forwarded alu_result instead of the CSR
// value (fixed in src/utoss_riscv.sv, mem_forward_result).

class csr_program_test_base extends uvm_test;
  `uvm_component_utils(csr_program_test_base)
  core_program_env env;
  virtual core_uvm_if vif;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual core_uvm_if)::get(this, "", "core_vif", vif))
      `uvm_fatal("NOVIF", "core_uvm_if was not configured")
    env = core_program_env::type_id::create("env", this);
  endfunction

  // Override: build the program and its expected register writes.
  virtual function core_program_item build_program();
    return null;
  endfunction

  task run_phase(uvm_phase phase);
    core_program_sequence seq = core_program_sequence::type_id::create("seq");
    phase.raise_objection(this);
    vif.reset = 1'b1;
    repeat (2) @(posedge vif.clk);
    seq.program_item = build_program();
    seq.start(env.sequencer);
    phase.drop_objection(this);
  endtask
endclass

class csr_read_use_test extends csr_program_test_base;
  `uvm_component_utils(csr_read_use_test)

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  virtual function core_program_item build_program();
    core_program_item p = core_program_item::type_id::create("csr_read_use");
    bit [31:0] code[$];
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::addi(1, 0, 'h55));
    code.push_back(rv32_encoder::csr(CSR_MSCRATCH, 0, rv32_encoder::CSRRW, 1));  // mscratch = x1
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::csr(CSR_MSCRATCH, 2, rv32_encoder::CSRRS, 0));  // x2 = mscratch
    code.push_back(rv32_encoder::addi(3, 2, 0));                                 // x3 = x2 (rs1 path)
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::NOP);
    code.push_back(rv32_encoder::csr(CSR_MSCRATCH, 4, rv32_encoder::CSRRS, 0));  // x4 = mscratch
    code.push_back(rv32_encoder::add(5, 0, 4));                                  // x5 = x4 (rs2 path)
    code.push_back(rv32_encoder::addi(31, 0, 1));                                // done
    code.push_back(rv32_encoder::SPIN);
    foreach (code[i]) p.put_word(i, code[i]);
    p.put_word('h300 / 4, 'ha5a5_5a5a);   // sentinel checked by the scoreboard

    p.add_expected_write(1, 'h55);
    p.add_expected_write(2, 'h55);
    p.add_expected_write(3, 'h55);
    p.add_expected_write(4, 'h55);
    p.add_expected_write(5, 'h55);
    p.add_expected_write(31, 1);
    return p;
  endfunction
endclass
