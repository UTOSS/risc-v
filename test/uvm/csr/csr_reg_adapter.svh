// Translates between RAL operations and csr_items.
//
// reg2bus (RAL frontdoor -> driver):
//   write -> csrrw t2, csr, t1   (t1 = value)
//   read  -> csrrs t2, csr, x0   (no write attempt)
//
// bus2reg (driver result or monitor observation -> RAL/predictor). Every CSR
// instruction reads the old value, and most also write. The predictor can
// apply only one of the two, so:
//   - an instruction that writes is reported as a WRITE of the new value,
//   - one that does not write is reported as a READ of the old value
//     (and checked against the mirror when check_on_read is enabled),
//   - a trapped instruction is UVM_NOT_OK, so nothing is predicted,
//   - a non-CSR instruction gets an address outside the map and is ignored.

class csr_reg_adapter extends uvm_reg_adapter;
  `uvm_object_utils(csr_reg_adapter)

  // Address used for non-CSR instructions: not a CSR number, so not in the map.
  localparam uvm_reg_addr_t NOT_A_CSR = 'h1000;

  function new(string name = "csr_reg_adapter");
    super.new(name);
    supports_byte_enable = 0;
    provides_responses = 0;   // the driver fills in the request item itself
  endfunction

  virtual function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);
    csr_item it;
    if (rw.kind == UVM_WRITE)
      it = csr_item::create_op(CSR_RW, rw.addr[11:0], rw.data[31:0]);
    else
      it = csr_item::read(rw.addr[11:0]);
    return it;
  endfunction

  virtual function void bus2reg(uvm_sequence_item bus_item, ref uvm_reg_bus_op rw);
    csr_item it;
    if (!$cast(it, bus_item))
      `uvm_fatal("CSR_ADAPTER", "bus2reg: item is not a csr_item")
    rw.status = it.trapped ? UVM_NOT_OK : UVM_IS_OK;
    rw.byte_en = '1;
    rw.n_bits = 32;
    if (it.op == CSR_RAW) begin
      rw.kind = UVM_READ;
      rw.addr = NOT_A_CSR;
      rw.data = 0;
    end else if (it.writes_csr()) begin
      rw.kind = UVM_WRITE;
      rw.addr = it.addr;
      rw.data = it.written_value();
    end else begin
      rw.kind = UVM_READ;
      rw.addr = it.addr;
      rw.data = it.rdata;
    end
  endfunction
endclass
