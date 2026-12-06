// CSR tests. Each test runs one top-level sequence on csr_env.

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

  // Override to choose the sequence the test runs.
  virtual function csr_base_seq create_sequence();
    return csr_base_seq::type_id::create("seq");
  endfunction

  task run_phase(uvm_phase phase);
    csr_base_seq seq = create_sequence();
    phase.raise_objection(this);
    seq.start(env.sequencer);
    phase.drop_objection(this);
  endtask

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

  virtual function csr_base_seq create_sequence();
    csr_smoke_seq seq = csr_smoke_seq::type_id::create("seq");
    return seq;
  endfunction
endclass
