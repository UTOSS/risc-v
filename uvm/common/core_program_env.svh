// Runs whole programs on the core (core_program_driver) and checks them with
// core_program_scoreboard.

class core_program_env extends uvm_env;
  `uvm_component_utils(core_program_env)
  core_program_sequencer sequencer;
  core_program_driver driver;
  register_write_monitor writes;
  memory_write_monitor stores;
  trap_monitor traps;
  stall_monitor stalls;
  core_program_scoreboard scoreboard;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    sequencer = core_program_sequencer::type_id::create("sequencer", this);
    driver = core_program_driver::type_id::create("driver", this);
    writes = register_write_monitor::type_id::create("writes", this);
    stores = memory_write_monitor::type_id::create("stores", this);
    traps = trap_monitor::type_id::create("traps", this);
    stalls = stall_monitor::type_id::create("stalls", this);
    scoreboard = core_program_scoreboard::type_id::create("scoreboard", this);
  endfunction

  function void connect_phase(uvm_phase phase);
    driver.seq_item_port.connect(sequencer.seq_item_export);
    driver.ap.connect(scoreboard.program_fifo.analysis_export);
    writes.ap.connect(scoreboard.writes_fifo.analysis_export);
    stores.ap.connect(scoreboard.stores_fifo.analysis_export);
    traps.ap.connect(scoreboard.traps_fifo.analysis_export);
    stalls.ap.connect(scoreboard.stalls_fifo.analysis_export);
  endfunction
endclass
