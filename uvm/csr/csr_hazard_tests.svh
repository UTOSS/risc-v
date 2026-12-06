// Pipeline hazard tests for CSR instructions. These run whole programs
// (core_program_env) instead of single executive accesses, because hazards
// only appear when dependent instructions run back to back.
//
// csr_read_use_test: a CSR read whose result is used by the very next
// instruction, through both forwarding paths (rs1 and rs2). Regression test
// for a bug where the MEM stage forwarded alu_result instead of the CSR
// value (fixed in src/utoss_riscv.sv, mem_forward_result).
//
// csr_back_to_back_test: 15 CSR instructions with no gaps, covering every
// CSR operation, the WARL/read-only masks and an unimplemented CSR. Adjacent
// accesses to the same CSR must stall decode until the earlier write
// retires. Expected rd values come from the generated register model.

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

class csr_back_to_back_test extends csr_program_test_base;
  `uvm_component_utils(csr_back_to_back_test)
  localparam bit [31:0] PATTERN = 32'h1357_9BDF;
  localparam int UNIMPLEMENTED_CSR = 'h7C0;

  core_program_item p;
  csr_reg_block model;      // reference model: predicts each CSR's value
  bit [31:0] code[$];

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  // Append one CSR instruction and predict its effect. rs1 is a register
  // number, or the 5-bit immediate for the immediate forms.
  function void csr_op(int address, int rd, int funct3, int rs1);
    uvm_reg rg = model.default_map.get_reg_by_offset(address);
    bit immediate = funct3[2];
    bit [31:0] source = immediate ? rs1 : (rs1 == 0 ? 0 : p.seed_regs[rs1]);
    bit write_intent = (funct3[1:0] == rv32_encoder::CSRRW) || rs1 != 0;
    bit [31:0] old_value = (rg == null) ? 0 : rg.get_mirrored_value();
    bit [31:0] new_value;

    code.push_back(rv32_encoder::csr(address, rd, funct3, rs1));
    if (rd != 0) p.add_expected_write(rd, old_value);
    if (!write_intent || rg == null) return;
    case (funct3[1:0])
      rv32_encoder::CSRRW: new_value = source;
      rv32_encoder::CSRRS: new_value = old_value | source;
      default:             new_value = old_value & ~source;
    endcase
    void'(rg.predict(new_value, .kind(UVM_PREDICT_WRITE)));
  endfunction

  virtual function core_program_item build_program();
    p = core_program_item::type_id::create("csr_back_to_back");
    model = csr_reg_block::type_id::create("model");
    model.build();
    p.timeout_cycles = 240;
    p.min_stall_cycles = 1;
    p.add_seed_reg(1, PATTERN);
    p.add_seed_reg(2, 'h0000_000F);
    p.add_seed_reg(3, 'h0000_0003);
    p.add_seed_reg(4, 'h0000_0001);

    repeat (3) code.push_back(rv32_encoder::NOP);
    csr_op(CSR_MSCRATCH,      6,  rv32_encoder::CSRRW,  1);
    csr_op(CSR_MSCRATCH,      7,  rv32_encoder::CSRRS,  2);
    csr_op(CSR_MSCRATCH,      8,  rv32_encoder::CSRRC,  3);
    csr_op(CSR_MSCRATCH,      9,  rv32_encoder::CSRRS,  0);   // read only
    csr_op(CSR_MSCRATCH,      10, rv32_encoder::CSRRWI, 5);
    csr_op(CSR_MSCRATCH,      11, rv32_encoder::CSRRSI, 4);
    csr_op(CSR_MSCRATCH,      12, rv32_encoder::CSRRCI, 2);
    csr_op(CSR_MTVEC,         13, rv32_encoder::CSRRW,  1);   // MODE reads 0
    csr_op(CSR_MTVEC,         14, rv32_encoder::CSRRS,  4);
    csr_op(CSR_MEPC,          15, rv32_encoder::CSRRW,  1);   // bit 0 reads 0
    csr_op(CSR_MCAUSE,        16, rv32_encoder::CSRRW,  1);   // RESERVED reads 0
    csr_op(CSR_MHARTID,       17, rv32_encoder::CSRRW,  1);   // write ignored
    csr_op(CSR_MHARTID,       18, rv32_encoder::CSRRS,  2);
    csr_op(UNIMPLEMENTED_CSR, 19, rv32_encoder::CSRRW,  1);   // reads 0
    csr_op(UNIMPLEMENTED_CSR, 20, rv32_encoder::CSRRS,  2);
    code.push_back(rv32_encoder::addi(31, 0, 1));                // done
    code.push_back(rv32_encoder::SPIN);
    foreach (code[i]) p.put_word(i, code[i]);
    p.put_word('h300 / 4, 'ha5a5_5a5a);
    p.add_expected_write(31, 1);
    return p;
  endfunction
endclass
