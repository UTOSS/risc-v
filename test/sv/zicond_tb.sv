`include "test/sv/utils.svh"
`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/ext/zicond/types.svh"

module zicond_tb;

  import ext__zicond__types::*;

  logic [2:0]      funct3;
  logic [6:0]      funct7;
  opcode_t         opcode;
  zicond_control_t ctrl;
  logic [31:0]     a, b, out;

  ext__zicond__decoder u_decoder
    ( .funct3         ( funct3 )
    , .funct7         ( funct7 )
    , .opcode         ( opcode )
    , .zicond_control ( ctrl   )
    );

  ext__zicond__logic u_logic
    ( .a              ( a    )
    , .b              ( b    )
    , .zicond_control ( ctrl )
    , .out            ( out  )
    );

  task automatic check
    ( input [6:0]  f7
    , input [2:0]  f3
    , input [31:0] rs1
    , input [31:0] rs2
    , input [31:0] expected
    );
    opcode = OPCODE_OP;
    funct7 = f7;
    funct3 = f3;
    a = rs1;
    b = rs2;
    #1;
    `assert_equal(out, expected)
  endtask

  initial begin
    // czero.eqz
    check(7'b0000111, 3'b101, 32'h1234_5678, 32'd0, 32'd0);
    check(7'b0000111, 3'b101, 32'h1234_5678, 32'd1, 32'h1234_5678);

    // czero.nez
    check(7'b0000111, 3'b111, 32'h1234_5678, 32'd0, 32'h1234_5678);
    check(7'b0000111, 3'b111, 32'h1234_5678, 32'd1, 32'd0);

    // sr1 has the same funct3 as czero.eqz, but is not Zicond
    check(7'b0000000, 3'b101, 32'h1234_5678, 32'd1, 32'd0);
    `assert_equal(ctrl, ZICOND_CTRL__NONE)

    $display("zicond_tb passed");
    $finish;
  end

  `SETUP_VCD_DUMP(zicond_tb)

endmodule
