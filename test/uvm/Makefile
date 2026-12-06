VERILATOR ?= verilator
JOBS ?= 8
UTOSS_RISCV_CONFIG ?= RV32IZicsr
# UVM location: an explicit UVM_HOME wins. Otherwise use the devcontainer
# install, else a per-user install, which is downloaded on first build
# (see the uvm_pkg.sv rule below).
UVM_RELEASE := 1800.2-2020.3.1
UVM_LOCAL_ROOT := $(HOME)/.local/share/uvm
UVM_LOCAL_HOME := $(UVM_LOCAL_ROOT)/$(UVM_RELEASE)/src
UVM_HOME ?= $(firstword $(wildcard /opt/uvm/$(UVM_RELEASE)/src) $(UVM_LOCAL_HOME))
REPO_ROOT := $(abspath ../..)
BUILD_DIR := build
ALU_BIN := $(BUILD_DIR)/alu/Valu_uvm_top
CORE_BIN := $(BUILD_DIR)/core/Vcore_uvm_top
# Full-core bench sources, in compile order: interface, shared package, bench packages, top.
CORE_TB_SRCS := common/core_uvm_if.sv common/core_uvm_pkg.sv ecall/ecall_uvm_pkg.sv \
	csr/ral/csr_ral_pkg.sv csr/csr_uvm_pkg.sv tb/core_uvm_top.sv
CORE_TB_DEPS := $(CORE_TB_SRCS) $(wildcard common/*.svh ecall/*.svh csr/*.svh)
CSR_TESTS := csr_smoke_test csr_hw_reset_test csr_bit_bash_test csr_directed_test \
	csr_ecall_side_effect_test csr_read_use_test csr_back_to_back_test
# Tests that expose known, still-open RTL bugs. Not part of `run` (CI) until
# the bug is fixed; then move the test to CSR_TESTS.
KNOWN_BUG_TESTS :=
ROOT_MAKE := $(MAKE) -s --no-print-directory -C $(REPO_ROOT)
CORE_SRCS := $(addprefix $(REPO_ROOT)/,$(shell $(ROOT_MAKE) print_srcs ENV=simulation UTOSS_RISCV_CONFIG=$(UTOSS_RISCV_CONFIG)))
CORE_SRCS := $(filter-out $(REPO_ROOT)/envs/simulation/top_tb.sv,$(CORE_SRCS))

ifeq ($(wildcard $(UVM_HOME)/uvm_pkg.sv),)
ifneq ($(UVM_HOME),$(UVM_LOCAL_HOME))
$(error Cannot find $(UVM_HOME)/uvm_pkg.sv; UVM_HOME must point to UVM's src directory)
endif
endif
ifneq ($(MAKECMDGOALS),run-alu)
ifeq ($(findstring Zicsr,$(UTOSS_RISCV_CONFIG)),)
$(error The full-core UVM tests require Zicsr, e.g. UTOSS_RISCV_CONFIG=RV32IZicsr)
endif
endif

COMMON_FLAGS := --binary --timing -j $(JOBS) -sv -Wno-fatal \
	+define+UVM_NO_DPI +incdir+$(UVM_HOME) +incdir+$(REPO_ROOT) \
	-Wno-WIDTHTRUNC -Wno-WIDTHEXPAND -Wno-TIMESCALEMOD -I$(REPO_ROOT)

.PHONY: all setup run run-alu run-ecall run-csr run-known-bugs run-test check-csr-spec clean
all: $(ALU_BIN) $(CORE_BIN)

# Download and install UVM per user when no install is found. Runs once.
setup: $(UVM_HOME)/uvm_pkg.sv
	@echo "Using UVM_HOME=$(UVM_HOME)"
$(UVM_LOCAL_HOME)/uvm_pkg.sv:
	UVM_INSTALL_ROOT=$(UVM_LOCAL_ROOT) sh install_uvm.sh

$(ALU_BIN): Makefile alu/alu_uvm.sv $(REPO_ROOT)/src/modules/ALU_ALUdecoder/ALU.sv $(UVM_HOME)/uvm_pkg.sv
	mkdir -p $(BUILD_DIR)/alu
	$(VERILATOR) $(COMMON_FLAGS) --top-module alu_uvm_top --Mdir $(BUILD_DIR)/alu \
		-o Valu_uvm_top $(UVM_HOME)/uvm_pkg.sv \
		$(REPO_ROOT)/src/modules/ALU_ALUdecoder/ALU.sv alu/alu_uvm.sv

$(CORE_BIN): Makefile $(CORE_TB_DEPS) $(CORE_SRCS) $(UVM_HOME)/uvm_pkg.sv
	mkdir -p $(BUILD_DIR)/core
	$(VERILATOR) $(COMMON_FLAGS) +define+UTOSS_RISCV__ENABLE_ZICSR_EXT \
		+incdir+common +incdir+ecall +incdir+csr \
		--top-module core_uvm_top --Mdir $(BUILD_DIR)/core \
		-o Vcore_uvm_top $(UVM_HOME)/uvm_pkg.sv $(CORE_SRCS) $(CORE_TB_SRCS)

run: run-alu run-ecall run-csr

run-alu: $(ALU_BIN)
	./$(ALU_BIN) +UVM_TESTNAME=alu_smoke_test

run-ecall: $(CORE_BIN)
	./$(CORE_BIN) +UVM_TESTNAME=ecall_smoke_test
	./$(CORE_BIN) +UVM_TESTNAME=ecall_relocated_test
	./$(CORE_BIN) +UVM_TESTNAME=ecall_wrong_path_test
	./$(CORE_BIN) +UVM_TESTNAME=ecall_decode_negative_test

run-csr: check-csr-spec $(CORE_BIN)
	for t in $(CSR_TESTS); do ./$(CORE_BIN) +UVM_TESTNAME=$$t || exit 1; done

run-known-bugs: $(CORE_BIN)
	for t in $(KNOWN_BUG_TESTS); do ./$(CORE_BIN) +UVM_TESTNAME=$$t; done

# The CSR spec, the RTL and the generated register model must agree.
check-csr-spec:
	python3 csr/gen/gen_csr.py --check

# Run one full-core test: make -C test/uvm run-test TEST=ecall_smoke_test
run-test: $(CORE_BIN)
	@test -n "$(TEST)" || { echo 'Set TEST=<uvm test name>'; exit 1; }
	./$(CORE_BIN) +UVM_TESTNAME=$(TEST)

clean:
	python3 -c 'import shutil; shutil.rmtree("$(BUILD_DIR)", ignore_errors=True)'
