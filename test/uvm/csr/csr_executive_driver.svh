// Drives csr_items through the CSR executive. At the start of the run phase
// it boots the core with the executive (the only reset of the test), then
// runs each item as one mailbox command.

class csr_executive_driver extends uvm_driver #(csr_item);
  `uvm_component_utils(csr_executive_driver)
  virtual core_uvm_if vif;
  int unsigned boot_timeout_cycles = 200;
  int unsigned access_timeout_cycles = 200;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    super.build_phase(phase);
    if (!uvm_config_db#(virtual core_uvm_if)::get(this, "", "core_vif", vif))
      `uvm_fatal("NOVIF", "core_uvm_if was not configured")
  endfunction

  task run_phase(uvm_phase phase);
    csr_item it;
    boot();
    forever begin
      seq_item_port.get_next_item(it);
      access(it);
      `uvm_info("CSR_ACCESS", it.convert2string(), UVM_HIGH)
      seq_item_port.item_done();
    end
  endtask

  protected task boot();
    bit ok;
    core_loader::load(vif, csr_executive::build_image());
    wait_for_word(csr_executive::MBOX_READY, 1, boot_timeout_cycles, ok);
    if (!ok) `uvm_fatal("CSR_BOOT", "CSR executive did not signal READY")
  endtask

  protected task access(csr_item it);
    bit [31:0] word;
    bit ok;
    peek(csr_executive::MBOX_CMD, word);
    if (word != 0) `uvm_fatal("CSR_BUSY", "mailbox busy before a new access")
    poke(csr_executive::MBOX_TRAP, 0);
    poke(csr_executive::SLOT, csr_executive::slot_instruction(it));
    poke(csr_executive::MBOX_WDATA, it.wdata);
    poke(csr_executive::MBOX_CMD, 1);    // last: starts the access
    wait_for_word(csr_executive::MBOX_CMD, 0, access_timeout_cycles, ok);
    if (!ok) `uvm_fatal("CSR_TIMEOUT", $sformatf("no acknowledge for %s", it.convert2string()))
    peek(csr_executive::MBOX_RDATA, it.rdata);
    peek(csr_executive::MBOX_TRAP, word);
    it.trapped = word != 0;
    peek(csr_executive::MBOX_CAUSE, it.trap_cause);
  endtask

  // Write one memory word at the next negedge.
  protected task poke(int unsigned byte_addr, bit [31:0] data);
    @(negedge vif.clk);
    #1ps;
    vif.poke_index <= byte_addr / 4;
    vif.poke_data <= data;
    vif.poke_en <= 1'b1;
    @(negedge vif.clk);
    #1ps;
    vif.poke_en <= 1'b0;
  endtask

  // Read one memory word. The short delay lets the continuous assign settle.
  protected task peek(int unsigned byte_addr, output bit [31:0] data);
    vif.peek_index = byte_addr / 4;
    #1ps;
    data = vif.peek_data;
  endtask

  // Poll a memory word once per cycle until it equals value.
  protected task wait_for_word(int unsigned byte_addr, bit [31:0] value,
                               int unsigned timeout, output bit ok);
    bit [31:0] word;
    ok = 0;
    repeat (timeout) begin
      @(negedge vif.clk);
      #1ps;
      peek(byte_addr, word);
      if (word == value) begin
        ok = 1;
        return;
      end
    end
  endtask
endclass
