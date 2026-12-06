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
│   └── *_monitor.svh           register-write, memory-store and trap monitors
├── ecall/              ECALL bench, package ecall_uvm_pkg (scoreboard, env,
│                       program factory, four tests)
└── tb/core_uvm_top.sv  the single top module for all full-core benches
```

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
