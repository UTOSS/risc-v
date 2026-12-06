`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/interfaces/if_to_id_if.svh"
`include "src/interfaces/id_to_ex_if.svh"
`include "src/interfaces/ex_to_mem_if.svh"
`include "src/interfaces/ex_to_if_if.svh"
`include "src/interfaces/mem_to_wb_if.svh"
`include "src/interfaces/mem_bus.svh"
`include "src/ext/zicsr/types.svh"

// pipelined implementation of our core
module utoss_riscv
  #( parameter addr_t BOOT_ADDR = addr_t'(0) )
  ( input wire       clk
  , input wire       reset
  , mem_bus.consumer i_bus
  , mem_bus.consumer d_bus
  );

  // common declarations begin

  if_to_id_t  if_to_id_out;
  if_to_id_t  if_to_id_reg;

  id_to_ex_t  id_to_ex_out;
  id_to_ex_t  id_to_ex_reg;

  ex_to_if_t  ex_to_if_out;
  ex_to_mem_t ex_to_mem_out;
  ex_to_mem_t ex_to_mem_reg;

  mem_to_wb_t mem_to_wb_out;
  mem_to_wb_t mem_to_wb_reg;

  data_t      wb_result;
  reg_t       wb_rd;

  hazard_forward_a_t hz_forward_a;
  hazard_forward_b_t hz_forward_b;
  logic stall_f, stall_d, stall_e, flush_f, flush_d, flush_e;
`ifdef UTOSS_RISCV__ENABLE_M_EXT
  logic div_start_e, div_cancel_e;
`endif

  // Value forwarded from the MEM stage to EX: the rd value of the instruction
  // in MEM. For a CSR instruction that is the CSR read (csr_data), not
  // alu_result. Loads are not forwarded from MEM (the hazard unit stalls them).
  data_t      mem_forward_result;
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  assign mem_forward_result = (ex_to_mem_reg.result_src == RESULT_SRC__CSR_READ)
                            ? ex_to_mem_reg.csr_data
                            : ex_to_mem_reg.alu_result;
`else
  assign mem_forward_result = ex_to_mem_reg.alu_result;
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  ext__zicsr__types::csr_wb_request_t wb_csr_wb_request;
  ext__zicsr__types::csr_request_t id_csr_request;
  data_t csr_data;
  csr_hw_request_if mtvec_hw_request();
  csr_hw_request_if mepc_hw_request();
  csr_hw_request_if mcause_hw_request();
`endif

  // common declarations end

  // fetch stage start (@thatlittlegit)

  fetch_stage
    #( .BOOT_ADDR ( BOOT_ADDR ) )
    u_fetch_stage
    ( .if_to_id ( if_to_id_out )
    , .ex_to_if ( ex_to_if_out )

    , .clk     ( clk    )
    , .reset   ( reset  )
    , .stall_f ( stall_f )
    , .flush_f ( flush_f )

    , .imem__address ( i_bus.address   )
    , .imem__data    ( i_bus.read_data )

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    , .mtvec_hw_request ( mtvec_hw_request )
`endif
    );

  assign i_bus.write_data = data_t'(0);
  assign i_bus.write_enable = 4'b0;

  // fetch stage end
  // interface end @bugget

  // decode stage begin (@marwannismail)

  always_ff @ (posedge clk)
    if (reset)         if_to_id_reg <= '0;
    else if (flush_d)  if_to_id_reg <= '0;
    else if (!stall_d) if_to_id_reg <= if_to_id_out;

  decode_stage u_decode_stage
    ( .if_to_id ( if_to_id_reg )

    , .clk         ( clk                     )
    , .reset       ( reset                   )
    , .data        ( wb_result               )
    , .rd_wb       ( wb_rd                   )
    , .reg_write_w ( mem_to_wb_reg.reg_write )

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    , .csr_request ( id_csr_request )
    , .csr_data    ( csr_data       )
`endif

    , .id_to_ex ( id_to_ex_out )
    );

  // decode stage end

  // execute stage begin (@MSh-786 and tandr3w)

  always_ff @ (posedge clk)
    if (reset)         id_to_ex_reg <= '0;
    else if (flush_e)  id_to_ex_reg <= '0;
    else if (!stall_e) id_to_ex_reg <= id_to_ex_out;

`ifdef UTOSS_RISCV__ENABLE_M_EXT
  logic div_busy_e, div_done_e;
`endif
  execute_stage u_execute_stage
    ( .id_to_ex     ( id_to_ex_reg    )
`ifdef UTOSS_RISCV__ENABLE_M_EXT
    , .clk          ( clk             )
    , .reset        ( reset           )
    , .div_start_e  ( div_start_e     )
    , .div_cancel_e ( div_cancel_e    )
    , .div_busy_e   ( div_busy_e      )
    , .div_done_e   ( div_done_e      )

`endif
    , .hz_forward_a ( hz_forward_a )
    , .hz_forward_b ( hz_forward_b )

    , .wb_result      ( wb_result                )
    , .mem_alu_result ( mem_forward_result       )

    , .ex_to_mem ( ex_to_mem_out )
    , .ex_to_if  ( ex_to_if_out  )

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    , .mepc_hw_request   ( mepc_hw_request   )
    , .mcause_hw_request ( mcause_hw_request )
`endif
    );

  // execute stage end

  // memory stage begin (@Invisipac)

  always_ff @ (posedge clk)
    if (reset)        ex_to_mem_reg <= '0;
    else if (stall_e) ex_to_mem_reg <= '0;
    else              ex_to_mem_reg <= ex_to_mem_out;

  memory_stage u_memory_stage
  ( .ex_to_mem ( ex_to_mem_reg )

  , .mem_write_data   ( d_bus.write_data   )
  , .mem_write_enable ( d_bus.write_enable ) // TODO: Is this required?
  , .mem_address      ( d_bus.address      )

  , .mem_to_wb ( mem_to_wb_out)
  );

  // memory stage end

  // writeback stage begin (@TheDeepestSpace)

  always_ff @ (posedge clk)
    if (reset) mem_to_wb_reg <= '0;
    else       mem_to_wb_reg <= mem_to_wb_out;

  write_back_stage u_write_back_stage
    ( .from_memory ( mem_to_wb_reg )
    , .ex_to_mem   ( ex_to_mem_reg )

    , .data_from_memory ( d_bus.read_data         )
    , .result           ( wb_result               )
    , .rd               ( wb_rd                   )
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    , .csr_wb_request   ( wb_csr_wb_request       )
`endif
    );

  // writeback stage end

  // hazard module begin (@DanielTaoHuang123)

  hazard_unit u_hazard_unit
    ( .clk ( clk )

    , .rs1_d        ( id_to_ex_out.rs1        )
    , .rs2_d        ( id_to_ex_out.rs2        )
    , .rs1_e        ( id_to_ex_reg.rs1        )
    , .rs2_e        ( id_to_ex_reg.rs2        )
    , .rd_m         ( ex_to_mem_reg.rd        )
    , .rd_w         ( mem_to_wb_reg.rd        )
    , .rd_e         ( id_to_ex_reg.rd         )
    , .reg_write_m  ( ex_to_mem_reg.reg_write )
    , .reg_write_w  ( mem_to_wb_reg.reg_write )
    , .result_src_e ( id_to_ex_reg.result_src )
    , .pc_src_e     ( ex_to_if_out.pc_src     )

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    , .reg_write_e        ( id_to_ex_reg.reg_write                 )
    , .csr_instr_d        ( id_to_ex_out.csr_request.valid         )
    , .csr_write_intent_e ( id_to_ex_reg.csr_request.write_intent  )
    , .csr_write_intent_m ( ex_to_mem_reg.csr_request.write_intent )
    , .csr_write_intent_w ( mem_to_wb_reg.csr_request.write_intent )
    , .csr_addr_d         ( id_to_ex_out.csr_request.address       )
    , .csr_addr_e         ( id_to_ex_reg.csr_request.address       )
    , .csr_addr_m         ( ex_to_mem_reg.csr_request.address      )
    , .csr_addr_w         ( mem_to_wb_reg.csr_request.address      )
`endif

`ifdef UTOSS_RISCV__ENABLE_M_EXT
    , .div_e        ( id_to_ex_reg.is_div     )
    , .div_busy_e   ( div_busy_e              )
    , .div_done_e   ( div_done_e              )
    , .div_start_e  ( div_start_e             )
    , .div_cancel_e ( div_cancel_e            )
`endif
    , .forward_a_e  ( hz_forward_a  )
    , .forward_b_e  ( hz_forward_b  )
    , .stall_f      ( stall_f       )
    , .stall_d      ( stall_d       )
    , .stall_e      ( stall_e       )
    , .flush_f      ( flush_f       )
    , .flush_d      ( flush_d       )
    , .flush_e      ( flush_e       )
    );

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  csr_data u_csr_data
    ( .clk            ( clk   )
    , .reset          ( reset )

    , .csr_request    ( id_csr_request    )
    , .csr_wb_request ( wb_csr_wb_request )
    , .csr_data       ( csr_data          )

    , .mcause_hw_request ( mcause_hw_request )
    , .mepc_hw_request   ( mepc_hw_request   )
    , .mtvec_hw_request  ( mtvec_hw_request  )
    );
`endif

  // hazard module end

`ifdef UTOSS_PIPELINE_LOGGER
  Logger u_logger
    ( .clk   ( clk   )
    , .reset ( reset )

    , .if_stage      ( if_to_id_out  )
    , .id_stage      ( if_to_id_reg  )
    , .id_stage_out  ( id_to_ex_out  )
    , .ex_stage      ( id_to_ex_reg  )
    , .ex_stage_out  ( ex_to_mem_out )
    , .ex_to_if      ( ex_to_if_out  )
    , .mem_stage     ( ex_to_mem_reg )
    , .mem_stage_out ( mem_to_wb_out )
    , .wb_stage      ( mem_to_wb_reg )

    , .imem_address      ( i_bus.address      )
    , .dmem_address      ( d_bus.address      )
    , .dmem_read_data    ( d_bus.read_data    )
    , .dmem_write_data   ( d_bus.write_data   )
    , .dmem_write_enable ( d_bus.write_enable )

    , .wb_result ( wb_result )
    , .wb_rd     ( wb_rd     )

    , .stall_f ( stall_f )
    , .stall_d ( stall_d )
    , .flush_f ( flush_f )
    , .flush_d ( flush_d )
    , .flush_e ( flush_e )
    );
`endif
endmodule
