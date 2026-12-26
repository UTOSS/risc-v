`ifndef EXT__ZICOND__TYPES
`define EXT__ZICOND__TYPES

`include "src/timescale.svh"

/* verilator lint_off DECLFILENAME */
package ext__zicond__types;
/* verilator lint_on DECLFILENAME */
  typedef enum logic [1:0]
    { ZICOND_CTRL__NONE      = 2'b00
    , ZICOND_CTRL__CZERO_EQZ = 2'b01
    , ZICOND_CTRL__CZERO_NEZ = 2'b10
    } zicond_control_t;

endpackage

`endif
