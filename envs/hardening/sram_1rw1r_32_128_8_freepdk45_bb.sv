// Blackbox declaration for the OpenRAM-generated FreePDK45/Nangate45 1rw1r SRAM macro (128 words x
// 32 bits, byte-masked write on Port 0, read-only on Port 1). Used by Yosys/Slang elaboration so
// synthesis preserves the hard macro instead of flattening the behavioral simulation model.
(* blackbox *)
module sram_1rw1r_32_128_8_freepdk45
  ( input  wire        clk0
  , input  wire        csb0
  , input  wire        web0
  , input  wire [3:0]  wmask0
  , input  wire [6:0]  addr0
  , input  wire [31:0] din0
  , output wire [31:0] dout0
  , input  wire        clk1
  , input  wire        csb1
  , input  wire [6:0]  addr1
  , output wire [31:0] dout1
  );
endmodule
