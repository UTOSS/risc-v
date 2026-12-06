# Native SystemVerilog UVM verification with Verilator

This directory contains the repo's SystemVerilog UVM benches (`make test_uvm`
from the repo root). They replaced the earlier PyUVM benches.

```
test/uvm/
├── alu/alu_uvm.sv      standalone ALU bench (agent, reference model, scoreboard, coverage)
├── common/             reusable full-core components, package core_uvm_pkg
│   ├── core_uvm_if.sv          signals the benches drive and observe
│   ├── core_types.svh          register-write / store / trap event structs
│   ├── rv32_encoder.svh        RV32 instruction encoders for test programs
│   ├── core_loader.svh         boots the core with a program (shared by drivers)
│   ├── core_program_*.svh      run whole programs: item, sequencer, sequence,
│   │                           driver, scoreboard, env
│   └── *_monitor.svh           register-write, memory-store and trap monitors
├── ecall/              ECALL bench, package ecall_uvm_pkg (program factory, four tests)
├── csr/                CSR bench, package csr_uvm_pkg
│   ├── spec/utoss_csr.yaml     THE CSR SPEC: single source of truth (riscv-dv format)
│   ├── gen/gen_csr.py          generates ral/ from the spec; --check compares with RTL
│   ├── ral/csr_ral_pkg.sv      GENERATED register model (do not edit)
│   ├── csr_item.svh            one instruction run by the executive
│   ├── csr_executive.svh       resident program and mailbox memory map
│   ├── csr_executive_driver.svh, csr_monitor.svh   transport
│   ├── csr_reg_adapter.svh     RAL <-> csr_item
│   ├── csr_trap_predictor.svh  hardware CSR writes (trap entry) -> model
│   ├── csr_env.svh             env: RAL model, adapter, predictor, agents
│   ├── csr_*_seq.svh           sequences
│   ├── csr_tests.svh           register tests
│   └── csr_hazard_tests.svh    back-to-back program tests (pipeline hazards)
└── tb/core_uvm_top.sv  the single top module for all full-core benches
```

### How the CSR bench reaches the CSRs

CSRs are not memory-mapped and reset clears them, so the bench cannot reset
the core for every access. Instead it boots a small **executive** program
once per test. The executive polls a mailbox in memory. For each access the
driver:

1. writes one CSR instruction into a fixed instruction **slot**,
2. writes the operand, then sets the command word,
3. waits for the executive to run the slot, store `rd`, and clear the command.

Any CSR address and any CSR instruction form can be tested this way,
including unimplemented addresses. If an access traps, the executive's
handler records `mcause`, so the access reports a trap instead of hanging.
See the comment block in `csr/csr_executive.svh` for the memory map. A test
that writes `mtvec` must restore it to `csr_executive::HANDLER` afterwards.

### The CSR register model (RAL)

The CSR bench uses the textbook UVM register-layer setup:

```
sequences --(RAL write/read or csr_items)--> sequencer --> driver --> core
core --> csr_monitor --> uvm_reg_predictor (via csr_reg_adapter) --> mirror
core --> trap_monitor --> csr_trap_predictor --------------------> mirror
```

- **Explicit prediction:** the mirror follows what the monitor observes,
  not what was requested (`auto_predict` is off). `check_on_read` makes the
  predictor compare every observed read with the mirror.
- **Hardware writes:** mepc and mcause change on trap entry without a CSR
  instruction; `csr_trap_predictor` feeds those writes into the model.
  Future privileged features (mstatus on trap/mret, interrupts) go there too.
- **Built-in tests:** `uvm_reg_hw_reset_seq` and `uvm_reg_bit_bash_seq` run
  unchanged. Exclusions use the standard `NO_REG_*` resource attributes, and
  every exclusion logs its reason.

**Adding or changing a CSR:**
1. Edit `csr/spec/utoss_csr.yaml`.
2. Run `python3 test/uvm/csr/gen/gen_csr.py`.
3. Commit the spec and `csr/ral/csr_ral_pkg.sv` together.

`make -C test/uvm run-csr` (and CI) runs `gen_csr.py --check`. It fails if the
generated file is stale, or if the spec's address, reset value or write mask
disagrees with `src/ext/zicsr/csr_data.sv`.

### Known RTL bugs

`make -C test/uvm run-known-bugs` runs tests that expose open RTL bugs. These are
kept out of `run` (and CI) until the bug is fixed; then the test moves to
`CSR_TESTS` in the Makefile.

None open. Fixed so far:

- CSR read used by the next instruction got `alu_result` forwarded from the
  MEM stage instead of the CSR value. Fixed in `src/utoss_riscv.sv`
  (`mem_forward_result`); regression test `csr_read_use_test`.

Conventions:
- **One class per `.svh` file.** Each package's `.sv` file includes them in
  dependency order.
- **Every hierarchical reference into the core is in `tb/core_uvm_top.sv`.**
  Classes see the DUT only through `core_uvm_if`.
- **All full-core benches build into one binary.** Pick a test with
  `+UVM_TESTNAME`. A new bench adds a package directory, adds it to
  `CORE_TB_SRCS` in the Makefile, and is imported in `core_uvm_top`.

The ALU build compiles only the ALU RTL. The core build compiles the
simulation core with Zicsr.

## Requirements and UVM installation

- Verilator with SystemVerilog UVM support
- make and a C++20-capable compiler
- Accellera UVM 2020.3.1 source tree, installed by the devcontainer at
  `/opt/uvm/1800.2-2020.3.1/src` and exposed as `UVM_HOME`

Run these targets inside the devcontainer. For another environment, set
`UVM_HOME` to the installed UVM `src` directory.

## Build and run

```sh
make -C test/uvm run                              # Everything (installs UVM first if needed)
make -C test/uvm run-alu                          # Standalone ALU bench
make -C test/uvm run-ecall                        # Four full-core ECALL tests; requires Zicsr
make -C test/uvm run-csr                          # CSR spec check + CSR tests
make -C test/uvm run-known-bugs                   # tests for open RTL bugs (expected to fail)
make -C test/uvm run-test TEST=ecall_smoke_test   # One full-core test
make -C test/uvm setup                            # Only find or install UVM
```

UVM is found automatically:
1. If `UVM_HOME` is set, it is used.
2. Otherwise the devcontainer install at `/opt/uvm/1800.2-2020.3.1/src` is used.
3. Otherwise a per-user install at `~/.local/share/uvm` is used. If that is
   missing too, `test/uvm/install_uvm.sh` downloads it on the first build and
   checks its SHA-256.

This works on Linux and macOS. The only other requirement is Verilator 5.x.

The default core configuration is `UTOSS_RISCV_CONFIG=RV32IZicsr`. Build
products are kept separately in `test/uvm/build/alu/` and `test/uvm/build/core/`. Each
bench compiles its own UVM library model on its first build.
