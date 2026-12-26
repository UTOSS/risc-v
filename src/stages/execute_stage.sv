`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/interfaces/id_to_ex_if.svh"
`include "src/interfaces/ex_to_mem_if.svh"
`include "src/interfaces/ex_to_if_if.svh"

module execute_stage
  ( input id_to_ex_t id_to_ex
`ifdef UTOSS_RISCV__ENABLE_M_EXT
  , input logic clk
  , input logic reset
`endif
  , input hazard_forward_a_t hz_forward_a
  , input hazard_forward_b_t hz_forward_b

  , input data_t wb_result
  , input data_t mem_alu_result

`ifdef UTOSS_RISCV__ENABLE_M_EXT
  /* verilator lint_off UNUSEDSIGNAL */
  , input logic div_start_e
  /* verilator lint_on UNUSEDSIGNAL */
  , input logic div_cancel_e
  , output logic div_busy_e
  , output logic div_done_e
`endif
  , output ex_to_if_t ex_to_if
  , output ex_to_mem_t ex_to_mem

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  , csr_hw_request_if.hw mcause_hw_request
  , csr_hw_request_if.hw mepc_hw_request
`endif
  );

  data_t alu_input_a;
  data_t alu_input_b;
  data_t safe_rd1; // hazard-safe version of rd1
  data_t safe_rd2; // hazard-safe version of rd2
  data_t alu_result;
`ifdef UTOSS_RISCV__ENABLE_M_EXT
  data_t mul_result;
  /* verilator lint_off UNUSEDSIGNAL */
  logic mul_done;
  /* verilator lint_on UNUSEDSIGNAL */
  data_t div_result;
`endif
  data_t final_result;
  logic zero_flag;

`ifdef UTOSS_RISCV__ENABLE_B_EXT
  data_t zbb_result, zbkb_result, zbkx_result, zba_result;
  logic  zbb_zero_flag, zbkb_zero_flag, zbkx_zero_flag;
  logic [1:0] zba_inst;
  logic       zba_selected;
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICOND_EXT
  data_t zicond_result;
`endif


  // ALU computation

  always_comb
    case (hz_forward_a)
      HAZARD_FORWARD_A__EXECUTE_RD1:       safe_rd1 = id_to_ex.rd1;
      HAZARD_FORWARD_A__WRITE_BACK_RESULT: safe_rd1 = wb_result;
      HAZARD_FORWARD_A__MEMORY_ALU_RESULT: safe_rd1 = mem_alu_result;
      default:                             safe_rd1 = 'x;
    endcase

  always_comb
    case (hz_forward_b)
      HAZARD_FORWARD_B__EXECUTE_RD2:       safe_rd2 = id_to_ex.rd2;
      HAZARD_FORWARD_B__WRITE_BACK_RESULT: safe_rd2 = wb_result;
      HAZARD_FORWARD_B__MEMORY_ALU_RESULT: safe_rd2 = mem_alu_result;
      default:                             safe_rd2 = 'x;
    endcase

  always_comb
    case (id_to_ex.alu_src_a)
      ALU_SRC_A__RD1: alu_input_a = safe_rd1;
      ALU_SRC_A__PC:  alu_input_a = id_to_ex.pc_cur;
      default:        alu_input_a = 'x;
    endcase

  always_comb
    case (id_to_ex.alu_src_b)
      ALU_SRC_B__RD2:     alu_input_b = safe_rd2;
      ALU_SRC_B__IMM_EXT: alu_input_b = id_to_ex.imm_ext;
      default:            alu_input_b = 'x;
    endcase

  logic [`PROCESSOR_BITNESS - 1:0] alu_result_base;
  logic zero_flag_base;
  ALU alu
    ( .a              ( alu_input_a          )
    , .b              ( alu_input_b          )
    , .alu_control    ( id_to_ex.alu_control )
    , .out            ( alu_result_base      )
    , .zeroE          ( zero_flag_base       ) //added bases for local
    );

`ifdef UTOSS_RISCV__ENABLE_M_EXT
  MUL mul
    ( .clk      ( clk                  )
    , .rst_n    ( ~reset               )
    , .start_i  ( id_to_ex.is_mul      )
    , .rs1_i    ( alu_input_a          )
    , .rs2_i    ( alu_input_b          )
    , .op_i     ( id_to_ex.mul_control )
    , .result_o ( mul_result           )
    , .ready_o  ( mul_done             )
    );
`endif

`ifdef UTOSS_RISCV__ENABLE_M_EXT
  DIV div
    ( .clk       ( clk                  )
    , .rst_n     ( ~reset               )
    , .start_i   ( div_start_e          )
    , .op_i      ( id_to_ex.div_control )
    , .rs1_i     ( alu_input_a          )
    , .rs2_i     ( alu_input_b          )
    , .result_o  ( div_result           )
    , .ready_o   ( div_done_e           )
    , .busy_o    ( div_busy_e           )
    );
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICOND_EXT
  ext__zicond__logic u_ext__zicond__logic
    ( .a              ( alu_input_a             )
    , .b              ( alu_input_b             )
    , .zicond_control ( id_to_ex.zicond_control )
    , .out            ( zicond_result           )
    );
`endif

  assign final_result =
`ifdef UTOSS_RISCV__ENABLE_M_EXT
    id_to_ex.is_mul ? mul_result :
    id_to_ex.is_div ? div_result :
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICOND_EXT
    id_to_ex.zicond_control != ext__zicond__types::ZICOND_CTRL__NONE ? zicond_result :
`endif
    alu_result;

`ifdef UTOSS_RISCV__ENABLE_B_EXT
  zbb u_zbb
    ( .a              ( alu_input_a            )
    , .b              ( alu_input_b            )
    , .b_alu_control  ( id_to_ex.b_alu_control )
    , .out            ( zbb_result             )
    , .zeroE          ( zbb_zero_flag          )
    );
  zbkb u_zbkb
    ( .a              ( alu_input_a            )
    , .b              ( alu_input_b            )
    , .b_alu_control  ( id_to_ex.b_alu_control )
    , .out            ( zbkb_result            )
    , .zeroE          ( zbkb_zero_flag         )
    );
  zbkx u_zbkx
    ( .a              ( alu_input_a            )
    , .b              ( alu_input_b            )
    , .b_alu_control  ( id_to_ex.b_alu_control )
    , .out            ( zbkx_result            )
    , .zeroE          ( zbkx_zero_flag         )
    );
  // zba is decoded by the B decoder but was never instantiated, so sh1add/sh2add/
  // sh3add used to reach this point with a control the other ALUs ignore and
  // produced 0. It selects its operation with a 2-bit code, and reports 0 for
  // every other control, so its output can be OR-ed in like the others.
  assign zba_inst     = ext__b__types::zba_inst(id_to_ex.b_alu_control);
  assign zba_selected = (id_to_ex.b_alu_control == ext__b__types::B_ALU_CTRL__SH1ADD)
                     || (id_to_ex.b_alu_control == ext__b__types::B_ALU_CTRL__SH2ADD)
                     || (id_to_ex.b_alu_control == ext__b__types::B_ALU_CTRL__SH3ADD);

  zba u_zba
    ( .reg1   ( alu_input_a            )
    , .reg2   ( alu_input_b            )
    , .inst   ( zba_inst               )
    , .funct3 ( 3'b000                 )
    , .funct7 ( 7'b0000000             )
    , .out    ( zba_result             )
    );

  always_comb
    if (id_to_ex.b_alu_control != ext__b__types::B_ALU_CTRL__NONE) begin
        alu_result = zbb_result    | zbkb_result    | zbkx_result    | zba_result;
        zero_flag  = zbb_zero_flag | zbkb_zero_flag | zbkx_zero_flag
                   | (zba_selected & (zba_result == '0));
    end else begin
        alu_result = alu_result_base;
        zero_flag  = zero_flag_base;
    end
`else
  assign alu_result = alu_result_base;
  assign zero_flag  = zero_flag_base;
`endif

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
   ecall_processor u_ecall_processor
    ( .enable ( id_to_ex.is_ecall )

    , .pc ( id_to_ex.pc_cur )

    , .mepc_hw_request   ( mepc_hw_request   )
    , .mcause_hw_request ( mcause_hw_request )
    );
`endif

  typedef enum logic [2:0]
    { FUNCT3__BEQ  = 3'b000
    , FUNCT3__BNE  = 3'b001
    , FUNCT3__BLT  = 3'b100
    , FUNCT3__BGE  = 3'b101
    , FUNCT3__BLTU = 3'b110
    , FUNCT3__BGEU = 3'b111
    } funct3_branch_t;

  logic jump_e;
  logic branch_e;
  pc_src_t pc_src;
  addr_t pc_target;

  assign jump_e = id_to_ex.jump;
  assign branch_e = id_to_ex.branch;

  always_comb
    case (id_to_ex.pc_target_kind)
      PC_TARGET_KIND__RELATIVE: pc_target = id_to_ex.pc_cur + id_to_ex.imm_ext;

      // here the control FSM arranges for the computation to have been done via the ALU, i.e. to
      // add the register value to imm_ext to abvoid building another adder
      PC_TARGET_KIND__ABSOLUTE: pc_target = alu_result;
      default:                  pc_target = addr_t'('x);
    endcase

  logic branch_condition_met;
  always_comb
    case (id_to_ex.funct3)
      FUNCT3__BEQ:               branch_condition_met =  zero_flag;
      FUNCT3__BNE:               branch_condition_met = ~zero_flag;
      FUNCT3__BLT, FUNCT3__BLTU: branch_condition_met =  alu_result[0];
      FUNCT3__BGE, FUNCT3__BGEU: branch_condition_met = ~alu_result[0];
      default:                   branch_condition_met =  zero_flag;
    endcase

  logic should_branch;
  assign should_branch = jump_e
    | (branch_e & branch_condition_met)
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
    | id_to_ex.is_ecall
`endif
;

  assign pc_src =
    should_branch ?
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
      (id_to_ex.is_ecall ? PC_SRC__MTVEC : PC_SRC__ALU_RESULT)
`else
      (PC_SRC__ALU_RESULT)
`endif
      : PC_SRC__INCREMENT;

  assign ex_to_mem.result_src   = id_to_ex.result_src;
  assign ex_to_mem.mem_write    = id_to_ex.mem_write;
  assign ex_to_mem.reg_write    = id_to_ex.reg_write;
  assign ex_to_mem.funct3       = id_to_ex.funct3;
  assign ex_to_mem.write_data_e = safe_rd2;
  assign ex_to_mem.rd           = id_to_ex.rd;
  assign ex_to_mem.alu_result   = final_result;
  assign ex_to_mem.pc_cur       = id_to_ex.pc_cur;
  assign ex_to_mem.pc_plus_4    = id_to_ex.pc_plus_4;
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  assign ex_to_mem.csr_request  = id_to_ex.csr_request;
  assign ex_to_mem.csr_data     = id_to_ex.csr_data;
`endif
  assign ex_to_if.imm_ext       = id_to_ex.imm_ext;
  assign ex_to_if.pc_src        = pc_src;
  assign ex_to_if.pc_target     = pc_target;
  assign ex_to_if.pc_old        = id_to_ex.pc_cur;

`ifdef UTOSS_RISCV__ENABLE_M_EXT
  wire unused = &{id_to_ex.rs1, id_to_ex.rs2, div_cancel_e};
`else
  wire unused = &{id_to_ex.rs1, id_to_ex.rs2};
`endif

endmodule
