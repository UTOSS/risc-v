`include "src/headers/params.svh"
`include "src/headers/types.svh"
`include "src/interfaces/mem_bus.svh"

module memory_map
  #( parameter SIZE = 128
  , parameter addr_t BOOT_ADDR = addr_t'(0)
  )
  ( input  wire        clk
  , input  wire        reset

  // this output port exists to avoid memory from getting optimized away since we dont have any
  // peripherals consuming the data at the top level
  , output reg  [31:0] gpio_out

  , mem_bus.memory d_bus
  , mem_bus.memory i_bus
  );

  localparam bit [31:0] GPIO_ADDRESS = 32'h10000000;

  localparam int ADDR_LSB   = 2;
  localparam int ADDR_WIDTH = $clog2(SIZE);

  addr_t d_offset;
  addr_t i_offset;

  assign d_offset = d_bus.address - BOOT_ADDR;
  assign i_offset = i_bus.address - BOOT_ADDR;

  wire [ADDR_WIDTH - 1:0] mem_data_index  = d_offset[ADDR_LSB + ADDR_WIDTH - 1 : ADDR_LSB];
  wire [ADDR_WIDTH - 1:0] mem_instr_index = i_offset[ADDR_LSB + ADDR_WIDTH - 1 : ADDR_LSB];

  wire unused = &{d_offset[`PROCESSOR_BITNESS - 1 : ADDR_LSB + ADDR_WIDTH]
                , d_offset[ADDR_LSB - 1 : 0]
                , i_offset[`PROCESSOR_BITNESS - 1 : ADDR_LSB + ADDR_WIDTH]
                , i_offset[ADDR_LSB - 1 : 0]};

  wire        is_gpio = (d_bus.address == GPIO_ADDRESS);
  wire [31:0] mem_rdata;

  // Unified dual-port (1rw1r) OpenRAM SRAM macro:
  //   Port 0 (RW): data bus (active-low csb0/web0, 4-bit active-high byte write mask)
  //   Port 1 (R):  instruction fetch bus (active-low csb1)
  sram_1rw1r_32_128_8_freepdk45 u_sram
    ( .clk0   ( clk                                       )
    , .csb0   ( is_gpio                                   )
    , .web0   ( reset || is_gpio || !(|d_bus.write_enable) )
    , .wmask0 ( d_bus.write_enable                        )
    , .addr0  ( mem_data_index                            )
    , .din0   ( d_bus.write_data                          )
    , .dout0  ( mem_rdata                                 )
    , .clk1   ( clk                                       )
    , .csb1   ( 1'b0                                      )
    , .addr1  ( mem_instr_index                           )
    , .dout1  ( i_bus.read_data                           )
    );

  assign d_bus.read_data = is_gpio ? gpio_out : mem_rdata;

  always @(posedge clk) begin
    if (reset) begin
      gpio_out <= '0;
    end else if (is_gpio) begin
      if (|d_bus.write_enable) gpio_out <= d_bus.write_data;
    end
  end

endmodule
