/* verilator lint_off TIMESCALEMOD */
`include "src/timescale.svh"
`include "src/headers/types.svh"
`include "src/interfaces/mem_bus.svh"

module coremark_tb
 #( parameter int unsigned MEM_WORDS = 65536 // 256 KB (power of 2)
  , parameter addr_t       BOOT_ADDR = 32'h0000_0000
  );

  localparam int unsigned SIZE_W = $clog2(MEM_WORDS);

  localparam addr_t MMIO_BASE       = 32'h1000_0000;
  localparam addr_t MMIO_PUTCHAR    = 32'h1000_0000;
  localparam addr_t MMIO_BENCH_CTRL = 32'h1000_0004;
  localparam addr_t MMIO_EXIT       = 32'h1000_0008;
  localparam addr_t MMIO_CYCLE_LO   = 32'h1000_0010;
  localparam addr_t MMIO_CYCLE_HI   = 32'h1000_0014;
  localparam addr_t MMIO_INSTRET_LO = 32'h1000_0018;
  localparam addr_t MMIO_INSTRET_HI = 32'h1000_001C;

  logic clk;
  logic reset;

  mem_bus i_bus();
  mem_bus d_bus();

  /* verilator lint_off UNUSEDSIGNAL */
  wire unused_ibus = &{1'b0, i_bus.write_data, i_bus.write_enable};
  /* verilator lint_on UNUSEDSIGNAL */

  utoss_riscv
    #( .BOOT_ADDR ( BOOT_ADDR ) )
    uut
    ( .clk   ( clk            )
    , .reset ( reset          )
    , .i_bus ( i_bus.consumer )
    , .d_bus ( d_bus.consumer )
    );

  // Dual-port synchronous RAM (matching envs/simulation/memory.sv timing)
  reg [31:0] M [0:MEM_WORDS - 1];

  /* verilator lint_off UNUSEDSIGNAL */
  addr_t i_base_addr;
  addr_t d_base_addr;
  /* verilator lint_on UNUSEDSIGNAL */
  logic  d_is_mmio;

  assign i_base_addr = i_bus.address - BOOT_ADDR;
  assign d_base_addr = d_bus.address - BOOT_ADDR;
  assign d_is_mmio   = (d_bus.address[31:16] == MMIO_BASE[31:16]);

  // global & timed-region performance counters
  longint unsigned total_cycles;
  longint unsigned total_instret;

  logic            bench_active;
  longint unsigned bench_cycles;
  longint unsigned bench_instret;
  longint unsigned bench_stall_cycles;
  longint unsigned bench_flush_cycles;

  logic            sim_done;
  int              sim_exit_code;

  // every valid non-bubble instruction reaching WB has pc_plus_4 != 0 (all reset/flush/stall
  // bubbles zero the pipeline register).
  wire instr_retired = (uut.mem_to_wb_reg.pc_plus_4 != 32'h0000_0000);
  wire any_stall     = uut.stall_f || uut.stall_d || uut.stall_e;
  wire any_flush     = uut.flush_d || uut.flush_e;

  // clock generator (100 MHz sim period; only cycle counts matter)
  initial begin
    clk = 1'b0;
    forever #5 clk = ~clk;
  end

  // synchronous instruction/data memory + MMIO
  always_ff @(posedge clk) begin
    i_bus.read_data <= M[i_base_addr[SIZE_W + 1:2]];

    if (d_is_mmio) begin
      case (d_bus.address)
        MMIO_CYCLE_LO:   d_bus.read_data <= total_cycles[31:0];
        MMIO_CYCLE_HI:   d_bus.read_data <= total_cycles[63:32];
        MMIO_INSTRET_LO: d_bus.read_data <= total_instret[31:0];
        MMIO_INSTRET_HI: d_bus.read_data <= total_instret[63:32];
        default:         d_bus.read_data <= 32'h0000_0000;
      endcase
    end else begin
      d_bus.read_data <= M[d_base_addr[SIZE_W + 1:2]];
      if (d_bus.write_enable[0]) M[d_base_addr[SIZE_W + 1:2]][ 7: 0] <= d_bus.write_data[ 7: 0];
      if (d_bus.write_enable[1]) M[d_base_addr[SIZE_W + 1:2]][15: 8] <= d_bus.write_data[15: 8];
      if (d_bus.write_enable[2]) M[d_base_addr[SIZE_W + 1:2]][23:16] <= d_bus.write_data[23:16];
      if (d_bus.write_enable[3]) M[d_base_addr[SIZE_W + 1:2]][31:24] <= d_bus.write_data[31:24];
    end
  end

  // performance counters and MMIO write side-effects
  always_ff @(posedge clk) begin
    if (reset) begin
      total_cycles       <= 64'd0;
      total_instret      <= 64'd0;
      bench_active       <= 1'b0;
      bench_cycles       <= 64'd0;
      bench_instret      <= 64'd0;
      bench_stall_cycles <= 64'd0;
      bench_flush_cycles <= 64'd0;
      sim_done           <= 1'b0;
      sim_exit_code      <= 0;
    end else begin
      total_cycles <= total_cycles + 64'd1;
      if (instr_retired) begin
        total_instret <= total_instret + 64'd1;
      end

      if (bench_active) begin
        bench_cycles <= bench_cycles + 64'd1;
        if (instr_retired) begin
          bench_instret <= bench_instret + 64'd1;
        end
        if (any_stall) begin
          bench_stall_cycles <= bench_stall_cycles + 64'd1;
        end else if (any_flush) begin
          bench_flush_cycles <= bench_flush_cycles + 64'd1;
        end
      end

      if (d_is_mmio && (|d_bus.write_enable)) begin
        case (d_bus.address)
          MMIO_PUTCHAR: begin
            $write("%c", d_bus.write_data[7:0]);
            $fflush();
          end
          MMIO_BENCH_CTRL: begin
            if (d_bus.write_data != 32'd0) begin
              bench_active       <= 1'b1;
              bench_cycles       <= 64'd0;
              bench_instret      <= 64'd0;
              bench_stall_cycles <= 64'd0;
              bench_flush_cycles <= 64'd0;
            end else begin
              bench_active <= 1'b0;
            end
          end
          MMIO_EXIT: begin
            sim_done      <= 1'b1;
            sim_exit_code <= int'(d_bus.write_data);
          end
          default:;
        endcase
      end
    end
  end

  initial begin
    string           mem_file;
    string           vcd_path;
    string           isa_cfg;
    string           report_path;
    string           json_path;
    int              report_fd;
    int              json_fd;
    longint unsigned max_cycles;
    int              iterations;
    real             cpi;
    real             ipc;
    real             cm_per_mhz;
    real             stall_pct;
    real             flush_pct;

    // zero-initialize RAM before loading image so .bss is deterministic
    for (int i = 0; i < MEM_WORDS; i = i + 1) begin
      M[i] = 32'h0000_0000;
    end

    if (!$value$plusargs("MEM=%s", mem_file)) begin
      $fatal(1, "ERROR: +MEM=<path> plusarg is required.");
    end
    $readmemh(mem_file, M);

    if ($value$plusargs("VCD_PATH=%s", vcd_path)) begin
      $dumpfile(vcd_path);
      $dumpvars(0, coremark_tb);
    end

    if (!$value$plusargs("MAX_CYCLES=%d", max_cycles)) begin
      max_cycles = 64'd50000000;
    end
    if (!$value$plusargs("ITERATIONS=%d", iterations)) begin
      iterations = 1;
    end
    if (!$value$plusargs("ISA=%s", isa_cfg)) begin
      isa_cfg = "unknown";
    end

    reset = 1'b1;
    @(posedge clk);
    #1;
    reset = 1'b0;

    while (!sim_done && (total_cycles < max_cycles)) begin
      @(posedge clk);
      #1;
    end

    if (!sim_done) begin
      $display("\n[COREMARK] TIMEOUT after %0d cycles!", total_cycles);
      $fatal(1, "CoreMark simulation timed out.");
    end

    cpi = (bench_instret > 0) ? (real'(bench_cycles) / real'(bench_instret)) : 0.0;
    ipc = (bench_cycles  > 0) ? (real'(bench_instret) / real'(bench_cycles)) : 0.0;
    cm_per_mhz = (bench_cycles > 0) ? ((real'(iterations) * 1.0e6) / real'(bench_cycles)) : 0.0;
    stall_pct  = (bench_cycles > 0) ? (100.0 * real'(bench_stall_cycles) / real'(bench_cycles)) : 0.0;
    flush_pct  = (bench_cycles > 0) ? (100.0 * real'(bench_flush_cycles) / real'(bench_cycles)) : 0.0;

    $display("\n=======================================================");
    $display("              UTOSS-RISC-V COREMARK METRICS");
    $display("=======================================================");
    $display("  ISA Config             : %s", isa_cfg);
    $display("  Iterations             : %0d", iterations);
    $display("  Timed Cycles           : %0d", bench_cycles);
    $display("  Instructions Retired   : %0d", bench_instret);
    $display("  CPI (Cycles / Instret) : %0.4f", cpi);
    $display("  IPC (Instret / Cycle)  : %0.4f", ipc);
    $display("  CoreMark / MHz         : %0.4f", cm_per_mhz);
    $display("  Stall Cycles (timed)   : %0d (%0.2f%%)", bench_stall_cycles, stall_pct);
    $display("  Flush Cycles (timed)   : %0d (%0.2f%%)", bench_flush_cycles, flush_pct);
    $display("  Total Sim Cycles       : %0d", total_cycles);
    $display("  Total Sim Instret      : %0d", total_instret);
    $display("  Exit Code              : %0d", sim_exit_code);
    $display("=======================================================\n");

    if ($value$plusargs("REPORT_PATH=%s", report_path)) begin
      report_fd = $fopen(report_path, "w");
      if (report_fd == 0) begin
        $fatal(1, "ERROR: Failed to open report file %s", report_path);
      end
      $fwrite(report_fd, "ISA Config             : %s\n", isa_cfg);
      $fwrite(report_fd, "Iterations             : %0d\n", iterations);
      $fwrite(report_fd, "Timed Cycles           : %0d\n", bench_cycles);
      $fwrite(report_fd, "Instructions Retired   : %0d\n", bench_instret);
      $fwrite(report_fd, "CPI (Cycles / Instret) : %0.4f\n", cpi);
      $fwrite(report_fd, "IPC (Instret / Cycle)  : %0.4f\n", ipc);
      $fwrite(report_fd, "CoreMark / MHz         : %0.4f\n", cm_per_mhz);
      $fwrite(report_fd, "Stall Cycles (timed)   : %0d (%0.2f%%)\n", bench_stall_cycles, stall_pct);
      $fwrite(report_fd, "Flush Cycles (timed)   : %0d (%0.2f%%)\n", bench_flush_cycles, flush_pct);
      $fwrite(report_fd, "Total Sim Cycles       : %0d\n", total_cycles);
      $fwrite(report_fd, "Total Sim Instret      : %0d\n", total_instret);
      $fclose(report_fd);
    end

    if ($value$plusargs("JSON_PATH=%s", json_path)) begin
      json_fd = $fopen(json_path, "w");
      if (json_fd == 0) begin
        $fatal(1, "ERROR: Failed to open JSON metrics file %s", json_path);
      end
      $fwrite(json_fd, "{\n");
      $fwrite(json_fd, "  \"schema_version\": 1,\n");
      $fwrite(json_fd, "  \"flow\": \"coremark\",\n");
      $fwrite(json_fd, "  \"config\": {\n");
      $fwrite(json_fd, "    \"isa\": \"%s\",\n", isa_cfg);
      $fwrite(json_fd, "    \"iterations\": %0d\n", iterations);
      $fwrite(json_fd, "  },\n");
      $fwrite(json_fd, "  \"metrics\": {\n");
      $fwrite(json_fd, "    \"cpi\": %0.6f,\n", cpi);
      $fwrite(json_fd, "    \"ipc\": %0.6f,\n", ipc);
      $fwrite(json_fd, "    \"coremark_per_mhz\": %0.6f,\n", cm_per_mhz);
      $fwrite(json_fd, "    \"cycles\": %0d,\n", bench_cycles);
      $fwrite(json_fd, "    \"instret\": %0d,\n", bench_instret);
      $fwrite(json_fd, "    \"stall_cycles\": %0d,\n", bench_stall_cycles);
      $fwrite(json_fd, "    \"flush_cycles\": %0d,\n", bench_flush_cycles);
      $fwrite(json_fd, "    \"stall_pct\": %0.4f,\n", stall_pct);
      $fwrite(json_fd, "    \"flush_pct\": %0.4f,\n", flush_pct);
      $fwrite(json_fd, "    \"total_cycles\": %0d,\n", total_cycles);
      $fwrite(json_fd, "    \"total_instret\": %0d,\n", total_instret);
      $fwrite(json_fd, "    \"exit_code\": %0d\n", sim_exit_code);
      $fwrite(json_fd, "  }\n");
      $fwrite(json_fd, "}\n");
      $fclose(json_fd);
    end

    if (sim_exit_code != 0) begin
      $fatal(1, "CoreMark exited with non-zero code %0d", sim_exit_code);
    end

    $finish;
  end

endmodule
