`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/ext/zicond/types.svh"

/* verilator lint_off DECLFILENAME */
module ext__zicond__logic
/* verilator lint_on DECLFILENAME */
  ( input data_t a
  , input data_t b
  , input ext__zicond__types::zicond_control_t zicond_control
  , output data_t out
  );

  import ext__zicond__types::*;

  always_comb
    case (zicond_control)
      ZICOND_CTRL__CZERO_EQZ:
        if (b == 0) out = '0;
        else        out = a;
      ZICOND_CTRL__CZERO_NEZ:
        if (b != 0) out = '0;
        else        out = a;
      default: out = '0;
    endcase

endmodule
