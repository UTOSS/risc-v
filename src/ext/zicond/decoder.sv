`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/ext/zicond/types.svh"

/* verilator lint_off DECLFILENAME */
module ext__zicond__decoder
/* verilator lint_on DECLFILENAME */
  ( input [2:0] funct3
  , input [6:0] funct7
  , input opcode_t opcode
  , output ext__zicond__types::zicond_control_t zicond_control
  );

  import ext__zicond__types::*;

  localparam bit [6:0] FUNCT7_ZICOND__CZERO = 7'b0000111;

  always_comb
    if (opcode == OPCODE_OP && funct7 == FUNCT7_ZICOND__CZERO)
      case (funct3)
        3'b101: zicond_control  = ZICOND_CTRL__CZERO_EQZ;
        3'b111: zicond_control  = ZICOND_CTRL__CZERO_NEZ;
        default: zicond_control = ZICOND_CTRL__NONE;
      endcase
    else zicond_control = ZICOND_CTRL__NONE;

endmodule
