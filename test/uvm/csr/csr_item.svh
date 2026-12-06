// One instruction executed on the core by the CSR executive: usually a CSR
// instruction, or (op = CSR_RAW) any other instruction such as ECALL.

typedef enum int {
  CSR_RAW = 0,                       // not a CSR instruction: run raw_instr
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
  bit [31:0] wdata;        // rs1 value; for the immediate forms, the 5-bit immediate
  bit rs1_is_x0;           // register forms: encode rs1 = x0
  bit [31:0] raw_instr;    // CSR_RAW only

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

  // Whether the instruction attempts a CSR write. By the spec, CSRRS/CSRRC
  // with rs1 = x0, and CSRRSI/CSRRCI with immediate 0, do not write.
  function bit writes_csr();
    case (op)
      CSR_RW, CSR_RWI: return 1;
      CSR_RS, CSR_RC:  return !rs1_is_x0;
      CSR_RSI, CSR_RCI: return wdata[4:0] != 0;
      default: return 0;
    endcase
  endfunction

  // The value the CSR holds after the instruction (before field masking),
  // given the old value in rdata.
  function bit [31:0] written_value();
    case (op)
      CSR_RW, CSR_RWI:  return wdata;
      CSR_RS, CSR_RSI:  return rdata | wdata;
      CSR_RC, CSR_RCI:  return rdata & ~wdata;
      default: return rdata;
    endcase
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

  static function csr_item create_op(csr_op_e op, bit [11:0] addr, bit [31:0] wdata,
                                     bit rs1_is_x0 = 0);
    csr_item it = new("csr_op");
    it.op = op;
    it.addr = addr;
    it.wdata = it.is_immediate() ? wdata[4:0] : (rs1_is_x0 ? 0 : wdata);
    it.rs1_is_x0 = rs1_is_x0 && !it.is_immediate();
    return it;
  endfunction

  static function csr_item create_raw(bit [31:0] instr);
    csr_item it = new("csr_raw");
    it.op = CSR_RAW;
    it.raw_instr = instr;
    return it;
  endfunction

  // Rebuild the request from an executed slot instruction and the rs1 value
  // (used by the monitor).
  static function csr_item decode(bit [31:0] instr, bit [31:0] rs1_value);
    csr_item it = new("csr_observed");
    bit [2:0] funct3 = instr[14:12];
    bit [4:0] rs1 = instr[19:15];
    if (instr[6:0] != 7'h73 || funct3 == 0 || funct3 == 4) begin
      it.op = CSR_RAW;
      it.raw_instr = instr;
      return it;
    end
    it.op = csr_op_e'(funct3);
    it.addr = instr[31:20];
    if (it.is_immediate()) it.wdata = rs1;
    else if (rs1 == 0) it.rs1_is_x0 = 1;
    else it.wdata = rs1_value;
    return it;
  endfunction

  function string convert2string();
    if (op == CSR_RAW)
      return $sformatf("RAW %08h%s", raw_instr, trapped ? $sformatf(" TRAPPED cause=%0d", trap_cause) : "");
    return $sformatf("%s csr=%03h %s -> rdata=%08h%s", op.name(), addr,
                     rs1_is_x0 ? "rs1=x0" : $sformatf("wdata=%08h", wdata), rdata,
                     trapped ? $sformatf(" TRAPPED cause=%0d", trap_cause) : "");
  endfunction
endclass
