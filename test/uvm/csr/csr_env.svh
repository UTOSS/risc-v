// CSR environment, in the textbook RAL layout:
//
//   sequences --(RAL write/read or csr_items)--> sequencer --> driver --> core
//   core --> csr_monitor --> predictor (via adapter) --> regmodel mirror
//   core --> trap_monitor --> csr_trap_predictor -----> regmodel mirror
//
// Prediction is explicit: the mirror follows what the monitor observes, not
// what the RAL frontdoor requested (auto_predict is off). check_on_read makes
// the predictor compare every observed read with the mirror.

class csr_env extends uvm_env;
  `uvm_component_utils(csr_env)

  csr_reg_block regmodel;
  csr_reg_adapter adapter;
  uvm_reg_predictor #(csr_item) predictor;

  uvm_sequencer #(csr_item) sequencer;
  csr_executive_driver driver;
  csr_monitor monitor;
  trap_monitor traps;
  csr_trap_predictor trap_predictor;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    // A test may provide its own model through the config DB.
    if (!uvm_config_db#(csr_reg_block)::get(this, "", "regmodel", regmodel)) begin
      regmodel = csr_reg_block::type_id::create("regmodel");
      regmodel.build();
    end
    adapter = csr_reg_adapter::type_id::create("adapter");
    predictor = uvm_reg_predictor#(csr_item)::type_id::create("predictor", this);
    sequencer = uvm_sequencer#(csr_item)::type_id::create("sequencer", this);
    driver = csr_executive_driver::type_id::create("driver", this);
    monitor = csr_monitor::type_id::create("monitor", this);
    traps = trap_monitor::type_id::create("traps", this);
    trap_predictor = csr_trap_predictor::type_id::create("trap_predictor", this);
  endfunction

  function void connect_phase(uvm_phase phase);
    driver.seq_item_port.connect(sequencer.seq_item_export);

    regmodel.default_map.set_sequencer(sequencer, adapter);
    regmodel.default_map.set_auto_predict(0);
    regmodel.default_map.set_check_on_read(1);

    predictor.map = regmodel.default_map;
    predictor.adapter = adapter;
    monitor.ap.connect(predictor.bus_in);

    trap_predictor.regmodel = regmodel;
    traps.ap.connect(trap_predictor.analysis_export);
  endfunction
endclass
