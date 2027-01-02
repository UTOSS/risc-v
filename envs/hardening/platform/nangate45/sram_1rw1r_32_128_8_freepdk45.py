"""OpenRAM configuration for the Nangate45/FreePDK45 unified dual-port (1rw1r) SRAM macro.

Built at container image build time (see .devcontainer/Dockerfile and infra/Dockerfile.ci)
into /opt/pdks/nangate45/sram/ (override destination via OPENRAM_OUT_DIR).
"""
import os

word_size = 32
num_words = 128
write_size = 8

num_rw_ports = 1
num_r_ports = 1
num_w_ports = 0

tech_name = "freepdk45"
nominal_corner_only = False
process_corners = ["TT"]
supply_voltages = [1.1]
temperatures = [25]

use_nix = False
route_supplies = True
supply_pin_type = "ring"
perimeter_pins = True
check_lvsdrc = False
analytical_delay = True
# Calibrated to Nangate45 standard-cell capacitance/slew ranges (dff_in_cap = 0.2091 fF ->
# max_capacitance = 104.55 fF, slew = 5 ps..250 ps).
load_scales = [1, 50, 500]
slew_scales = [1, 10, 50]

output_name = "sram_1rw1r_32_128_8_freepdk45"
output_path = os.environ.get("OPENRAM_OUT_DIR", "/opt/pdks/nangate45/sram")
