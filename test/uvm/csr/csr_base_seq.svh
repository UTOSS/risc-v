// Base for CSR sequences that run individual CSR instructions.
//
// Two styles of check:
//   expect_op / expect_read  compare against a value written in the test.
//   check_op / check_read    use the register model: the old value must
//                            match the mirror, then mirror(UVM_CHECK) checks
//                            the new value that the predictor computed.
// Addresses outside the model are unimplemented CSRs: they must read as 0.

class csr_base_seq extends uvm_sequence #(csr_item);
  `uvm_object_utils(csr_base_seq)
  csr_reg_block model;   // set by the test before start()

  function new(string name = "csr_base_seq");
    super.new(name);
  endfunction

  // ---- Running instructions ----

  // Run one CSR instruction; returns the item with its result.
  task run_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata, output csr_item it,
              input bit rs1_is_x0 = 0, input bit expect_trap = 0);
    it = csr_item::create_op(op, addr, wdata, rs1_is_x0);
    execute(it, expect_trap);
  endtask

  // Run any instruction in the slot (for example ECALL).
  task run_raw(bit [31:0] instr, output csr_item it, input bit expect_trap = 0);
    it = csr_item::create_raw(instr);
    execute(it, expect_trap);
  endtask

  protected task execute(csr_item it, bit expect_trap);
    start_item(it);
    finish_item(it);
    if (it.trapped != expect_trap)
      `uvm_error("CSR_TRAP", $sformatf("%s trap: %s", expect_trap ? "missing" : "unexpected",
                                       it.convert2string()))
  endtask

  // ---- Checks against explicit values ----

  task expect_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata, bit [31:0] expected_old);
    csr_item it;
    run_op(op, addr, wdata, it);
    check_value(it.convert2string(), it.rdata, expected_old);
  endtask

  task expect_read(bit [11:0] addr, bit [31:0] expected);
    csr_item it;
    run_op(CSR_RS, addr, 0, it, .rs1_is_x0(1));
    check_value(it.convert2string(), it.rdata, expected);
  endtask

  // ---- Checks against the register model ----

  task check_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata, bit rs1_is_x0 = 0);
    csr_item it;
    uvm_reg rg = model.default_map.get_reg_by_offset(addr);
    bit [31:0] expected_old = (rg == null) ? 0 : rg.get_mirrored_value();
    run_op(op, addr, wdata, it, rs1_is_x0);
    check_value({it.convert2string(), " (old value)"}, it.rdata, expected_old);
    check_read(addr);
  endtask

  // Read the CSR and compare it with the mirror (0 if unimplemented).
  task check_read(bit [11:0] addr);
    uvm_reg rg = model.default_map.get_reg_by_offset(addr);
    uvm_status_e status;
    if (rg == null) begin
      expect_read(addr, 0);
    end else begin
      rg.mirror(status, UVM_CHECK, .parent(this));
      if (status != UVM_IS_OK) `uvm_error("CSR_STATUS", $sformatf("mirror %s failed", rg.get_name()))
    end
  endtask

  protected function void check_value(string what, bit [31:0] actual, bit [31:0] expected);
    if (actual !== expected)
      `uvm_error("CSR_MISMATCH", $sformatf("%s: expected %08h, got %08h", what, expected, actual))
    else
      `uvm_info("CSR_OK", $sformatf("%s", what), UVM_MEDIUM)
  endfunction
endclass
