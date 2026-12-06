// One CSR instruction executed on the core by the CSR executive.

typedef enum int {
  CSR_RW  = rv32_encoder::CSRRW,
  CSR_RS  = rv32_encoder::CSRRS,
  CSR_RC  = rv32_encoder::CSRRC,
  CSR_RWI = rv32_encoder::CSRRWI,
  CSR_RSI = rv32_encoder::CSRRSI,
  CSR_RCI = rv32_encoder::CSRRCI
} csr_op_e;

class csr_item extends uvm_sequence_item;
  // Request
  csr_op_e op = CSR_RS;
  bit [11:0] addr;
  bit [31:0] wdata;        // rs1 value; for the immediate forms only [4:0] is used
  bit rs1_is_x0;           // encode rs1 = x0 (a pure read: no write attempt at all)

  // Response
  bit [31:0] rdata;        // old CSR value as written to rd
  bit trapped;             // the instruction trapped instead of completing
  bit [31:0] trap_cause;   // mcause seen by the trap handler

  `uvm_object_utils(csr_item)

  function new(string name = "csr_item");
    super.new(name);
  endfunction

  function bit is_immediate();
    return op inside {CSR_RWI, CSR_RSI, CSR_RCI};
  endfunction

  // A plain read: csrrs rd, csr, x0 does not write the CSR.
  static function csr_item read(bit [11:0] addr);
    csr_item it = new("csr_read");
    it.op = CSR_RS;
    it.addr = addr;
    it.wdata = 0;
    it.rs1_is_x0 = 1;
    return it;
  endfunction

  static function csr_item create_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata);
    csr_item it = new("csr_op");
    it.op = op;
    it.addr = addr;
    it.wdata = wdata;
    return it;
  endfunction

  function string convert2string();
    return $sformatf("%s csr=%03h wdata=%08h -> rdata=%08h%s", op.name(), addr, wdata, rdata,
                     trapped ? $sformatf(" TRAPPED cause=%0d", trap_cause) : "");
  endfunction
endclass
