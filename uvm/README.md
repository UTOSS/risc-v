# Native SystemVerilog UVM verification with Verilator

This directory contains the SystemVerilog UVM benches. They are replacing the
`PyUVM/` flows.

```
uvm/
├── alu/alu_uvm.sv      standalone ALU bench (agent, reference model, scoreboard, coverage)
├── common/             reusable full-core components, package core_uvm_pkg
│   ├── core_uvm_if.sv          signals the benches drive and observe
│   ├── core_types.svh          register-write / store / trap event structs
│   ├── rv32_encoder.svh        RV32 instruction encoders for test programs
│   ├── core_program_*.svh      program item, sequencer, sequence, driver
│   ├── core_loader.svh         boots the core with a program (shared by drivers)
│   └── *_monitor.svh           register-write, memory-store and trap monitors
├── ecall/              ECALL bench, package ecall_uvm_pkg (scoreboard, env,
│                       program factory, four tests)
├── csr/                CSR bench, package csr_uvm_pkg
│   ├── csr_item.svh            one CSR instruction (op, address, data, result)
│   ├── csr_executive.svh       resident program and mailbox memory map
│   ├── csr_executive_driver.svh  runs csr_items on the core, one at a time
│   ├── csr_*_seq.svh           sequences (base helpers, smoke)
│   └── csr_env.svh, csr_tests.svh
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
make -C uvm run                              # Everything (installs UVM first if needed)
make -C uvm run-alu                          # Standalone ALU bench
make -C uvm run-ecall                        # Four full-core ECALL tests; requires Zicsr
make -C uvm run-csr                          # CSR tests
make -C uvm run-test TEST=ecall_smoke_test   # One full-core test
make -C uvm setup                            # Only find or install UVM
```

UVM is found automatically:
1. If `UVM_HOME` is set, it is used.
2. Otherwise the devcontainer install at `/opt/uvm/1800.2-2020.3.1/src` is used.
3. Otherwise a per-user install at `~/.local/share/uvm` is used. If that is
   missing too, `uvm/install_uvm.sh` downloads it on the first build and
   checks its SHA-256.

This works on Linux and macOS. The only other requirement is Verilator 5.x.

The default core configuration is `UTOSS_RISCV_CONFIG=RV32IZicsr`. Build
products are kept separately in `uvm/build/alu/` and `uvm/build/core/`. Each
bench compiles its own UVM library model on its first build.
