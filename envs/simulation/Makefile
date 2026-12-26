BASE_INCLUDE_DIR := ../../
OUT_DIR          := out
BUILD_DIR        := build

VERILATOR        := verilator

CORE_SRC         := $(shell find $(BASE_INCLUDE_DIR)src -name "*.sv" -o -name "*.v")
LOCAL_SRCS       := $(wildcard *.sv)

UTOSS_RISCV_CONFIG ?= $(if $(RISCOF_ISA_STRING),$(RISCOF_ISA_STRING),RV32I)
UTOSS_BOOT_ADDR    ?= 32\'h0000_0000

UTOSS_RISCV_VERILATOR_DEFINES := \
	$(if $(findstring Zbb,$(UTOSS_RISCV_CONFIG)),-DUTOSS_RISCV__ENABLE_B_EXT) \
	$(if $(findstring Zicsr,$(UTOSS_RISCV_CONFIG)),-DUTOSS_RISCV__ENABLE_ZICSR_EXT) \
	$(if $(findstring Zicond,$(UTOSS_RISCV_CONFIG)),-DUTOSS_RISCV__ENABLE_ZICOND_EXT) \
	$(if $(findstring M,$(UTOSS_RISCV_CONFIG)),-DUTOSS_RISCV__ENABLE_M_EXT)

VERILATOR_FLAGS := -Wall --binary --trace --timing -sv -cc -O3 \
	-CFLAGS "-Wno-unknown-warning-option" \
	-I$(BASE_INCLUDE_DIR) \
	-Wno-fatal \
	-GBOOT_ADDR=$(UTOSS_BOOT_ADDR) \
	-DUTOSS_PIPELINE_LOGGER \
	$(UTOSS_RISCV_VERILATOR_DEFINES)

SIM_BIN := $(OUT_DIR)/top_sim

all: $(SIM_BIN)

$(SIM_BIN): $(LOCAL_SRCS) $(CORE_SRC)
	@mkdir -p $(OUT_DIR)
	@mkdir -p $(BUILD_DIR)
	$(VERILATOR) $(VERILATOR_FLAGS) \
		--top-module top_tb \
		--Mdir $(BUILD_DIR) \
		-o top_sim \
		$(LOCAL_SRCS) $(CORE_SRC)
	cp $(BUILD_DIR)/top_sim $@

run: $(SIM_BIN)
	$(SIM_BIN) $(if $(MEM),+MEM=$(MEM)) $(if $(CYCLES),+CYCLES=$(CYCLES)) $(if $(VCD),+VCD_PATH=$(VCD))

clean:
	@mkdir -p $(BUILD_DIR) $(OUT_DIR)
	@find $(BUILD_DIR) -mindepth 1 ! -name '.gitkeep' -delete
	@find $(OUT_DIR) -mindepth 1 ! -name '.gitkeep' -delete

.PHONY: all run clean
