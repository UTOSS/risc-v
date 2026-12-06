// CSR tests. csr_test_base builds csr_env; each test overrides run_body().
//
//   csr_smoke_test              executive transport, explicit expected values
//   csr_hw_reset_test           uvm_reg_hw_reset_seq: reset values
//   csr_bit_bash_test           uvm_reg_bit_bash_seq: every bit of every writable CSR
//   csr_directed_test           every CSR instruction form, masks, read-only, unimplemented
//   csr_ecall_side_effect_test  hardware writes to mepc/mcause on ECALL

class csr_test_base extends uvm_test;
  `uvm_component_utils(csr_test_base)
  csr_env env;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    env = csr_env::type_id::create("env", this);
  endfunction

  task run_phase(uvm_phase phase);
    phase.raise_objection(this);
    // The executive installs its trap handler in mtvec while booting, before
    // any monitored access, so tell the model.
    void'(env.regmodel.mtvec.predict(csr_executive::HANDLER));
    run_body();
    phase.drop_objection(this);
  endtask

  virtual task run_body();
  endtask

  // Start a csr_base_seq-derived sequence with the register model.
  protected task start_csr_seq(csr_base_seq seq);
    seq.model = env.regmodel;
    seq.start(env.sequencer);
  endtask

  // Exclude one register from a built-in register sequence (UVM resource
  // attributes: NO_REG_TESTS, NO_REG_HW_RESET_TEST, NO_REG_BIT_BASH_TEST, ...).
  protected function void exclude(uvm_reg rg, string attribute, string reason);
    uvm_resource_db#(bit)::set({"REG::", rg.get_full_name()}, attribute, 1, this);
    `uvm_info("CSR_EXCLUDE", $sformatf("%s excluded from %s: %s", rg.get_name(), attribute, reason), UVM_LOW)
  endfunction

  // Exit with a failure status if anything went wrong, so make fails too.
  function void report_phase(uvm_phase phase);
    uvm_report_server server = uvm_report_server::get_server();
    if (server.get_severity_count(UVM_ERROR) + server.get_severity_count(UVM_FATAL) != 0)
      $fatal(1, "%s failed; see UVM errors above", get_type_name());
    `uvm_info("CSR_PASS", $sformatf("%s passed", get_type_name()), UVM_LOW)
  endfunction
endclass

class csr_smoke_test extends csr_test_base;
  `uvm_component_utils(csr_smoke_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual task run_body();
    start_csr_seq(csr_smoke_seq::type_id::create("seq"));
  endtask
endclass

class csr_hw_reset_test extends csr_test_base;
  `uvm_component_utils(csr_hw_reset_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual task run_body();
    uvm_reg_hw_reset_seq seq = uvm_reg_hw_reset_seq::type_id::create("seq");
    exclude(env.regmodel.mtvec, "NO_REG_HW_RESET_TEST",
            "the CSR executive writes its trap handler address while booting");
    seq.model = env.regmodel;
    seq.start(null);
  endtask
endclass

class csr_bit_bash_test extends csr_test_base;
  `uvm_component_utils(csr_bit_bash_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual task run_body();
    uvm_reg_bit_bash_seq seq = uvm_reg_bit_bash_seq::type_id::create("seq");
    uvm_reg regs[$];
    env.regmodel.get_registers(regs);
    foreach (regs[i])
      if (regs[i].get_rights() == "RO")
        exclude(regs[i], "NO_REG_BIT_BASH_TEST",
                "read-only CSR address space: the spec makes writes illegal");
    seq.model = env.regmodel;
    seq.start(null);
  endtask
endclass

class csr_directed_test extends csr_test_base;
  `uvm_component_utils(csr_directed_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual task run_body();
    start_csr_seq(csr_directed_seq::type_id::create("seq"));
  endtask
endclass

class csr_ecall_side_effect_test extends csr_test_base;
  `uvm_component_utils(csr_ecall_side_effect_test)
  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction
  virtual task run_body();
    start_csr_seq(csr_ecall_seq::type_id::create("seq"));
  endtask
endclass
