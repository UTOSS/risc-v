// RV32 instruction encoders used to build test programs.

class rv32_encoder;
  localparam bit [31:0] NOP = 32'h0000_0013;   // addi x0, x0, 0
  localparam bit [31:0] ECALL = 32'h0000_0073;
  localparam bit [31:0] SPIN = 32'h0000_006f;  // jal x0, 0 (jump to self)

  // CSR funct3 values. The immediate forms put a 5-bit immediate in rs1.
  localparam int CSRRW = 1;
  localparam int CSRRS = 2;
  localparam int CSRRC = 3;
  localparam int CSRRWI = 5;
  localparam int CSRRSI = 6;
  localparam int CSRRCI = 7;

  static function bit [31:0] addi(int rd, int rs1, int imm);
    return ((imm & 'hfff) << 20) | (rs1 << 15) | (rd << 7) | 'h13;
  endfunction

  static function bit [31:0] add(int rd, int rs1, int rs2);
    return (rs2 << 20) | (rs1 << 15) | (rd << 7) | 'h33;
  endfunction

  static function bit [31:0] csr(int address, int rd, int funct3, int rs1);
    return (address << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | 'h73;
  endfunction

  static function bit [31:0] sw(int rs2, int rs1, int offset);
    bit [11:0] imm;
    imm = offset;
    return (imm[11:5] << 25) | (rs2 << 20) | (rs1 << 15) | (2 << 12) | (imm[4:0] << 7) | 'h23;
  endfunction

  static function bit [31:0] lw(int rd, int rs1, int offset);
    return ((offset & 'hfff) << 20) | (rs1 << 15) | (2 << 12) | (rd << 7) | 'h03;
  endfunction

  static function bit [31:0] beq(int rs1, int rs2, int offset);
    bit [12:0] imm;
    imm = offset;
    return (imm[12] << 31) | (imm[10:5] << 25) | (rs2 << 20) | (rs1 << 15) |
           (imm[4:1] << 8) | (imm[11] << 7) | 'h63;
  endfunction

  static function bit [31:0] jalr(int rd, int rs1, int offset);
    return ((offset & 'hfff) << 20) | (rs1 << 15) | (rd << 7) | 'h67;
  endfunction

  static function bit [31:0] jal(int rd, int offset);
    bit [20:0] imm;
    imm = offset;
    return (imm[20] << 31) | (imm[10:1] << 21) | (imm[11] << 20) |
           (imm[19:12] << 12) | (rd << 7) | 'h6f;
  endfunction
endclass
