// Compares the observed register writes, stores and trap events against the
// streams the program item expects, in order. Any store is unexpected, and
// the sentinel word at 0x300 must still hold a5a5_5a5a (a wrong-path store
// would overwrite it), so programs must place that sentinel. Fetch and decode
// must always stall together, and a program with min_stall_cycles > 0 must
// stall at least that many cycles.

class core_program_scoreboard extends uvm_scoreboard;
  `uvm_component_utils(core_program_scoreboard)
  uvm_tlm_analysis_fifo #(core_program_item) program_fifo;
  uvm_tlm_analysis_fifo #(register_write_t) writes_fifo;
  uvm_tlm_analysis_fifo #(memory_write_t) stores_fifo;
  uvm_tlm_analysis_fifo #(trap_event_t) traps_fifo;
  uvm_tlm_analysis_fifo #(stall_event_t) stalls_fifo;
  virtual core_uvm_if vif;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    program_fifo = new("program", this);
    writes_fifo = new("writes", this);
    stores_fifo = new("stores", this);
    traps_fifo = new("traps", this);
    stalls_fifo = new("stalls", this);
    if (!uvm_config_db#(virtual core_uvm_if)::get(this, "", "core_vif", vif))
      `uvm_fatal("NOVIF", "core_uvm_if was not configured")
  endfunction

  function void check_phase(uvm_phase phase);
    core_program_item program_item;
    core_program_item extra_program;
    register_write_t wr;
    memory_write_t store;
    trap_event_t trap;
    stall_event_t stall;
    int stall_count = 0;
    int write_index = 0;
    int store_count = 0;
    int trap_index = 0;

    if (!program_fifo.try_get(program_item))
      `uvm_fatal("NO_PROGRAM", "program driver did not publish a program")
    if (program_fifo.try_get(extra_program))
      `uvm_fatal("PROGRAM_COUNT", "expected exactly one program")
    if (!program_item.completed)
      `uvm_error("TIMEOUT", $sformatf("completion timeout after %0d cycles; handler=%08h", program_item.elapsed_cycles, program_item.handler))

    while (writes_fifo.try_get(wr)) begin
      if (write_index >= program_item.expected_write_count)
        `uvm_error("EXTRA_WRITE", $sformatf("unexpected register write x%0d=%08h", wr.rd, wr.data))
      else if (wr !== program_item.expected_writes[write_index])
        `uvm_error("WRITE_MISMATCH", $sformatf("write %0d: expected x%0d=%08h, got x%0d=%08h", write_index,
                   program_item.expected_writes[write_index].rd, program_item.expected_writes[write_index].data,
                   wr.rd, wr.data))
      write_index++;
    end
    if (write_index != program_item.expected_write_count)
      `uvm_error("MISSING_WRITE", $sformatf("expected %0d register writes, observed %0d", program_item.expected_write_count, write_index))

    while (stores_fifo.try_get(store)) begin
      store_count++;
      `uvm_error("STORE", $sformatf("unexpected store address=%08h mask=%x data=%08h", store.address, store.mask, store.data))
    end

    while (traps_fifo.try_get(trap)) begin
      if (trap_index >= program_item.expected_trap_count)
        `uvm_error("EXTRA_TRAP", $sformatf("unexpected trap event %p", trap))
      else if (trap !== program_item.expected_traps[trap_index])
        `uvm_error("TRAP_MISMATCH", $sformatf("trap %0d expected %p got %p", trap_index, program_item.expected_traps[trap_index], trap))
      trap_index++;
    end
    if (trap_index != program_item.expected_trap_count)
      `uvm_error("MISSING_TRAP", $sformatf("expected %0d trap events, observed %0d", program_item.expected_trap_count, trap_index))

    while (stalls_fifo.try_get(stall)) begin
      stall_count++;
      if (stall.stall_f !== stall.stall_d)
        `uvm_error("STALL_SPLIT", $sformatf("stall_f=%0b but stall_d=%0b", stall.stall_f, stall.stall_d))
    end
    if (stall_count < program_item.min_stall_cycles)
      `uvm_error("NO_STALL", $sformatf("expected at least %0d stall cycles, observed %0d",
                 program_item.min_stall_cycles, stall_count))

    if (vif.sentinel !== 32'ha5a5_5a5a)
      `uvm_error("SENTINEL", $sformatf("wrong-path store changed sentinel to %08h", vif.sentinel))

    if (uvm_report_server::get_server().get_severity_count(UVM_ERROR) != 0)
      $fatal(1, "program scoreboard failed; see UVM errors above");
    `uvm_info("PROGRAM_PASS", "program results, trap events, flush side effects and completion match", UVM_LOW)
  endfunction
endclass
