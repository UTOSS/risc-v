// Base for CSR sequences: helpers that run one CSR instruction and check it.

class csr_base_seq extends uvm_sequence #(csr_item);
  `uvm_object_utils(csr_base_seq)

  function new(string name = "csr_base_seq");
    super.new(name);
  endfunction

  // Run one CSR instruction; returns the old CSR value written to rd.
  task run_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata, output bit [31:0] rdata);
    csr_item it = csr_item::create_op(op, addr, wdata);
    execute(it);
    rdata = it.rdata;
  endtask

  task read(bit [11:0] addr, output bit [31:0] rdata);
    csr_item it = csr_item::read(addr);
    execute(it);
    rdata = it.rdata;
  endtask

  // Run an op and check the value it returns in rd.
  task check_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata, bit [31:0] expected_old);
    bit [31:0] rdata;
    run_op(op, addr, wdata, rdata);
    check_value($sformatf("%s %03h, %08h", op.name(), addr, wdata), rdata, expected_old);
  endtask

  task check_read(bit [11:0] addr, bit [31:0] expected);
    bit [31:0] rdata;
    read(addr, rdata);
    check_value($sformatf("read %03h", addr), rdata, expected);
  endtask

  protected task execute(csr_item it);
    start_item(it);
    finish_item(it);
    if (it.trapped)
      `uvm_error("CSR_TRAP", $sformatf("unexpected trap: %s", it.convert2string()))
  endtask

  protected function void check_value(string what, bit [31:0] actual, bit [31:0] expected);
    if (actual !== expected)
      `uvm_error("CSR_MISMATCH", $sformatf("%s: expected %08h, got %08h", what, expected, actual))
    else
      `uvm_info("CSR_OK", $sformatf("%s = %08h", what, actual), UVM_MEDIUM)
  endfunction
endclass
