yosys -import

set utoss_riscv_config "RV32I"
if {[info exists ::env(UTOSS_RISCV_CONFIG)] && $::env(UTOSS_RISCV_CONFIG) ne ""} {
	set utoss_riscv_config $::env(UTOSS_RISCV_CONFIG)
}

set mem_size 128
if {[info exists ::env(MEM_SIZE)] && $::env(MEM_SIZE) ne ""} {
	set mem_size $::env(MEM_SIZE)
}

set boot_addr 0
if {[info exists ::env(BOOT_ADDR)] && $::env(BOOT_ADDR) ne ""} {
	set boot_addr $::env(BOOT_ADDR)
}

if {![info exists ::env(PDK_LIB)] || $::env(PDK_LIB) eq ""} {
	error "PDK_LIB environment variable is not set. Please specify PDK_LIB (e.g. export PDK_LIB=/path/to/library.lib)"
}
set pdk_lib $::env(PDK_LIB)
if {![file exists $pdk_lib]} {
	error "PDK_LIB file does not exist: $pdk_lib"
}

if {![info exists ::env(SRAM_LIB)] || $::env(SRAM_LIB) eq ""} {
	error "SRAM_LIB environment variable is not set."
}
set sram_lib $::env(SRAM_LIB)
if {![file exists $sram_lib]} {
	error "SRAM_LIB file does not exist: $sram_lib"
}

set out_dir "out"
if {[info exists ::env(OUT_DIR)] && $::env(OUT_DIR) ne ""} {
	set out_dir $::env(OUT_DIR)
}

set metrics_dir "metrics"
if {[info exists ::env(METRICS_DIR)] && $::env(METRICS_DIR) ne ""} {
	set metrics_dir $::env(METRICS_DIR)
}

set base_dir "../.."
if {[info exists ::env(BASE_DIR)] && $::env(BASE_DIR) ne ""} {
	set base_dir $::env(BASE_DIR)
}

set macro_args [list "-DUTOSS_RISCV_HARDENING" "-DUTOSS_RISCV_SYNTHESIS"]

if {[string first "Zbb" $utoss_riscv_config] >= 0} {
	lappend macro_args "-DUTOSS_RISCV__ENABLE_B_EXT"
}
if {[string first "Zicsr" $utoss_riscv_config] >= 0} {
	lappend macro_args "-DUTOSS_RISCV__ENABLE_ZICSR_EXT"
}
if {[string first "Zicond" $utoss_riscv_config] >= 0} {
	lappend macro_args "-DUTOSS_RISCV__ENABLE_ZICOND_EXT"
}
if {[string first "M" $utoss_riscv_config] >= 0} {
	lappend macro_args "-DUTOSS_RISCV__ENABLE_M_EXT"
}

file mkdir $out_dir
file mkdir $metrics_dir

plugin -i slang
yosys -import

set slang_cmd [list read_slang --top top --best-effort-hierarchy --single-unit --compat vcs \
    --unroll-limit 10000 \
    -GMEM_SIZE=$mem_size -GBOOT_ADDR=$boot_addr]

foreach m $macro_args {
    lappend slang_cmd $m
}

lappend slang_cmd "-I$base_dir" "-I$base_dir/src/headers" "-I$base_dir/src/interfaces" "-I$base_dir/src/ext/b" "-I$base_dir/src/ext/m" "-I$base_dir/src/ext/zicsr"

# Automatically collect all .sv files in src/
# With --top top, Slang only elaborates the design hierarchy rooted at top,
# ignoring uninstantiated modules like Logger.sv.
# Header files (.svh) are resolved automatically via `include and -I include paths.
set src_files [split [exec find "$base_dir/src" -name "*.sv"] "\n"]
foreach f $src_files {
	if {$f ne ""} {
		lappend slang_cmd $f
	}
}

# Synth environment files (including OpenRAM SRAM macro blackbox declaration)
lappend slang_cmd "sram_1rw1r_32_128_8_freepdk45_bb.sv"
lappend slang_cmd "memory_map.sv"
lappend slang_cmd "top.sv"

puts "Running: $slang_cmd"
eval $slang_cmd

read_liberty -lib $sram_lib
hierarchy -check -top top
synth -top top -noabc
dfflibmap -liberty $pdk_lib
abc -liberty $pdk_lib
clean

write_verilog -noattr "$out_dir/top_synth.v"
tee -o "$out_dir/stats.json" stat -json -liberty $pdk_lib -liberty $sram_lib -hierarchy
tee -o "$metrics_dir/stat_summary.txt" stat -liberty $pdk_lib -liberty $sram_lib -hierarchy
tee -o "$metrics_dir/cmos_transistor_stat.txt" stat -tech cmos

# ---------------------------------------------------------------------------
# Netlist for place & route (consumed by scripts/harden.tcl)
#
# Everything above reports pre-PnR numbers on the hierarchical netlist; from here on we only
# prepare a flat, PnR-friendly copy of it, so the pre-PnR metrics are not affected.
# ---------------------------------------------------------------------------

# give private ($-prefixed) cells public names *before* flattening, so that flattened instance
# names keep their hierarchical prefix (e.g. `core.u_decode_stage.RegFile._42_`); this is what
# lets the post-PnR report attribute area back to RTL hierarchy
# (`yosys` prefix: plain `rename` resolves to the Tcl builtin)
yosys rename -enumerate -pattern _%_ c:*
flatten
# constants must be driven by tie cells and nets must not be aliased via `assign`s
hilomap -singleton -hicell LOGIC1_X1 Z -locell LOGIC0_X1 Z
setundef -zero
splitnets -ports -format _
opt_clean -purge
# whatever aliasing is left (e.g. one net driving several output ports) gets an explicit buffer
insbuf -buf BUF_X1 A Z

write_verilog -noattr -noexpr -nohex -nodec "$out_dir/top_pnr.v"
