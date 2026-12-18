DIAGRAMS_DIR := diagrams
BLOCK_DIR    := $(DIAGRAMS_DIR)/block
TIMING_DIR   := $(DIAGRAMS_DIR)/timing
DRAWIO_SRC   := $(DIAGRAMS_DIR)/mas.drawio

# draw.io desktop CLI; runs headless under xvfb-run when no X display is available
DRAWIO       := drawio
DRAWIO_FLAGS := --transparent --no-sandbox --disable-gpu
XVFB_RUN     := $(if $(DISPLAY),,xvfb-run -a)
PYTHON       := python3

# Block diagrams: one SVG per page of mas.drawio
# <svg name>:<1-based page index in mas.drawio>
# Pages: 1 Top, 2 Fetch stage, 3 Zicsr, 4 ECALL
PAGES        := top:1 fetch_stage:2 zicsr:3 ecall:4
BLOCK_SVGS   := $(foreach p,$(PAGES),$(BLOCK_DIR)/$(firstword $(subst :, ,$(p))).svg)

# Timing diagrams: VCD-backed JSONs discovered from test/sv/ + WaveDrom JSON -> SVG (requires `pip install wavedrom`)
WAVES_DIR       := ../scripts/waves
TIMING_GEN_NAMES := $(shell $(PYTHON) $(WAVES_DIR)/generate_timing_diagrams.py --list)
TIMING_GEN_JSON := $(patsubst %,$(TIMING_DIR)/%.json,$(TIMING_GEN_NAMES))
TIMING_SRC      := $(sort $(wildcard $(TIMING_DIR)/*.json) $(TIMING_GEN_JSON))
TIMING_SVGS     := $(TIMING_SRC:.json=.svg)

SVG_TARGETS  := $(BLOCK_SVGS) $(TIMING_SVGS)
CHECK_FILES  := $(SVG_TARGETS) $(TIMING_GEN_JSON)

page_index = $(lastword $(subst :, ,$(filter $(1):%,$(PAGES))))

.PHONY: all diagrams block timing timing_json distclean test

all: diagrams

diagrams: block timing

block: $(BLOCK_SVGS)
	@echo "All block diagrams exported successfully in $(BLOCK_DIR)/"

timing_json:
	@echo "[WAVES] Generating WaveDrom JSONs from SV testbenches..."
	@$(PYTHON) $(WAVES_DIR)/generate_timing_diagrams.py

$(TIMING_GEN_JSON): timing_json

timing: $(TIMING_SVGS)
	@echo "All timing diagrams rendered successfully in $(TIMING_DIR)/"

$(BLOCK_DIR)/%.svg: $(DRAWIO_SRC) scripts/embed_svg_fonts.py $(wildcard fonts/*.woff2)
	@echo "[SVG]   Exporting page $(call page_index,$*) of $< -> $@..."
	@mkdir -p $(BLOCK_DIR)
	@# Electron logs harmless dbus errors when headless; only show its output on failure
	@$(XVFB_RUN) $(DRAWIO) --export --format svg --page-index $(call page_index,$*) \
		--output $@ $< $(DRAWIO_FLAGS) > $@.log 2>&1 || (cat $@.log; rm -f $@.log; exit 1)
	@rm -f $@.log
	@# draw.io gives the root <svg> a random id when a page uses light/dark adaptive colours; pin it
	@# so that re-exporting an unchanged page is byte-identical (the `test` target relies on this)
	@sed -i -E 's/ge-svg-[A-Za-z0-9_-]+/ge-svg-$*/g' $@
	@echo "[FONT]  Embedding fonts in $@..."
	@$(PYTHON) scripts/embed_svg_fonts.py $@
	@echo "[DONE]  $@"

$(TIMING_DIR)/%.svg: $(TIMING_DIR)/%.json scripts/render_wavedrom.py
	@echo "[WAVE]  Rendering $< -> $@..."
	@$(PYTHON) scripts/render_wavedrom.py $< $@
	@echo "[DONE]  $@"

distclean:
	@echo "Removing generated SVG files in $(BLOCK_DIR) and $(TIMING_DIR)..."
	@rm -f $(SVG_TARGETS)

# Verify diagram export and ensure resulting JSONs/SVGs have no uncommitted diffs
test:
	@echo "Testing diagram export..."
	@$(MAKE) -s -B diagrams
	@for f in $(CHECK_FILES); do \
		if [ ! -s "$$f" ]; then \
			echo "ERROR: $$f was not generated or is empty!"; \
			exit 1; \
		fi; \
		if ! git ls-files --error-unmatch "$$f" >/dev/null 2>&1; then \
			echo "ERROR: $$f is not checked in!"; \
			echo "Please run 'make diagrams' and git add $$f."; \
			exit 1; \
		fi; \
	done
	@echo "Checking that exported diagrams match checked-in files..."
	@if ! git diff --exit-code -- $(CHECK_FILES); then \
		echo "ERROR: Exported diagram files differ from checked-in files."; \
		echo "Please run 'make diagrams' and commit the updated files."; \
		exit 1; \
	fi
	@echo "All diagram tests passed (no diffs)!"
