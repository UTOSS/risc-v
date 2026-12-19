`include "src/timescale.svh"
`include "src/headers/params.svh"
`include "src/headers/types.svh"
`include "src/interfaces/if_to_id_if.svh"
`include "src/interfaces/ex_to_if_if.svh"

module fetch_stage
  #( parameter addr_t BOOT_ADDR = addr_t'(0) )
  ( output if_to_id_t if_to_id
  /* verilator lint_off UNUSEDSIGNAL */
  , input ex_to_if_t  ex_to_if
  /* verilator lint_on UNUSEDSIGNAL */

  , input wire clk
  , input wire reset
  , input wire stall_f
  , input wire flush_f

  , output addr_t imem__address
  , input data_t imem__data

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  , csr_hw_request_if.hw mtvec_hw_request
`endif
);
  // The use of distinct registers for prev, cur and next PC requires some explanation. Below is the
  // timing diagram of the instruction retireval and subsequenct passing of the relevant data to
  // decode stage. Importantly, notice the one clock-cycle lag between PC placed on the `imem
  // address` line and the instruction on the `imem data`, this is due to us using synchronous
  // memory for instructions (and data for that matter).
  //
  // When it comes to decode stage, it expects instruction to be passed along with the PC value that
  // corresponds to it. Therefore since the instruction "lags" by one cycle, hence the PC value has
  // to also lag by one cycle, and therefore we provide `pc_prev` to ID's `pc_cur`.
  //
  // fetch timeline:
  //                                     module snapshot
  //                                   +----------------+
  // imem address  : < prev PC       > | < cur PC     > | < next PC    > | < 2x next PC >
  // imem data     : < 2x prev instr > | < prev instr > | < cur instr  > | < next instr >
  // if->id.pc_cur : < 2x prev PC    > | < prev PC    > | < cur PC     > | < next PC    >
  //                                   |                |
  // decode timeline:                  |                |
  //                                   |                |
  // if->id.pc_cur :                   | < prev PC    > | < cur PC    > | < next PC    >
  // if->id.instr  :                   | < prev instr > | < cur instr > | < next instr >
  //                                   +----------------+

  // begin state management

  typedef enum logic [1:0]
    { STATE__START
    , STATE__SEND_TO_DECODE
    , STATE__STALL
    } state_t;

  state_t cur_state, next_state;

  always_ff @ (posedge clk)
    if (reset) cur_state <= STATE__START;
    else       cur_state <= next_state;

  always_comb
    case (cur_state)
      STATE__START:                  next_state = STATE__SEND_TO_DECODE;
      STATE__SEND_TO_DECODE:
        // we only stall if there is no need to flush; exmaple when stall and flush both occur: an
        // instruction in MEM tells the instruction in decode to stall, but in execute there is a
        // branch that needs to be taken, then fetch which is also expected to stall due to decode
        // being in stall actually needs to drop the instruction is fetching and start fetching the
        // correct one
        if (stall_f && !flush_f)     next_state = STATE__STALL;
        else                         next_state = STATE__SEND_TO_DECODE;
      STATE__STALL:
        if (stall_f && !flush_f)     next_state = STATE__STALL;
        else                         next_state = STATE__SEND_TO_DECODE;
      default:                       next_state = STATE__START;
    endcase

  // end state management

`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
  assign mtvec_hw_request.write_enable = 1'b0;
  assign mtvec_hw_request.write_data = '0;
`endif

  // begin instruction pointer handling

  addr_t pc_cur;  // register
  addr_t pc_prev; // register
  addr_t pc_next; // comb

  always_ff @ (posedge clk)
    if (reset)
      {pc_prev, pc_cur} <= {BOOT_ADDR, BOOT_ADDR};
    else if (next_state != STATE__STALL)
      {pc_prev, pc_cur} <= {pc_cur, pc_next};

  always_comb
    case (ex_to_if.pc_src)
      PC_SRC__INCREMENT:  pc_next = pc_cur + 32'h4;
      PC_SRC__ALU_RESULT: pc_next = ex_to_if.pc_target;
`ifdef UTOSS_RISCV__ENABLE_ZICSR_EXT
      PC_SRC__MTVEC:      pc_next = mtvec_hw_request.read_data;
`endif
      default:            pc_next = pc_cur + 32'h4;
    endcase

  assign imem__address = pc_cur;

  // end instruction pointer handling

  // begin instuction handling

  instr_t instr;         // comb
  instr_t stalled_instr; // register

  always_comb
    case (cur_state)
      STATE__START:          instr = '0;
      STATE__SEND_TO_DECODE: instr = imem__data;
      STATE__STALL:          instr = stalled_instr;
      default:               instr = '0;
    endcase

  always_ff @ (posedge clk)
    if (reset)
      stalled_instr <= '0;
    else if (flush_f)
      stalled_instr <= '0;
    else if (cur_state == STATE__SEND_TO_DECODE && next_state == STATE__STALL)
      stalled_instr <= imem__data;

  // end instruction handling

  // prepare data for decode stage

  assign if_to_id.instruction = instr;
  assign if_to_id.pc_cur      = pc_prev;
  assign if_to_id.pc_plus_4   = pc_prev + 32'h4; // TODO: revisit

endmodule
