# Elaborate the utoss_riscv RTL (`src/**/*.sv`) with Yosys + yosys-slang into a plain Verilog-2001
# netlist for Quartus Prime.
#
# Keeping `envs/de1-soc/top.sv` and `envs/de1-soc/memory_map.sv` outside of Yosys lets Quartus
# retain native M10K RAM inference, `.mif` initialization, and `make refresh_ram`, while `src/` gets
# full IEEE 1800-2017/2023 SV support matching the Hardening (Nangate45) and ECP5 flows and needs no
# manual `.qsf` source list.

yosys -import

set utoss_riscv_config "RV32I"
if {[info exists ::env(UTOSS_RISCV_CONFIG)] && $::env(UTOSS_RISCV_CONFIG) ne ""} {
	set utoss_riscv_config $::env(UTOSS_RISCV_CONFIG)
}

set out_dir "out"
if {[info exists ::env(OUT_DIR)] && $::env(OUT_DIR) ne ""} {
	set out_dir $::env(OUT_DIR)
}

set base_dir "../../.."
if {[info exists ::env(BASE_DIR)] && $::env(BASE_DIR) ne ""} {
	set base_dir $::env(BASE_DIR)
}

file mkdir $out_dir

# --------------------------------------------------------------------------------------------------
# 1. Generate the flat-wire shim used by read_slang (which does not support interface ports on the
#    top-level module) and the matching Quartus-side SystemVerilog bridge that reconnects `mem_bus`
#    for `envs/de1-soc/top.sv`.
# --------------------------------------------------------------------------------------------------
set flat_shim "$out_dir/utoss_riscv_flat.sv"
set fh [open $flat_shim w]
puts $fh {`include "src/interfaces/mem_bus.svh"

module utoss_riscv_flat
 #( parameter [31:0] BOOT_ADDR = 32'd0 )
  ( input  wire        clk
  , input  wire        reset
  , output wire [31:0] i_bus_address
  , output wire [31:0] i_bus_write_data
  , output wire [3:0]  i_bus_write_enable
  , input  wire [31:0] i_bus_read_data
  , output wire [31:0] d_bus_address
  , output wire [31:0] d_bus_write_data
  , output wire [3:0]  d_bus_write_enable
  , input  wire [31:0] d_bus_read_data
  );

  mem_bus i_bus();
  mem_bus d_bus();

  assign i_bus_address      = i_bus.address;
  assign i_bus_write_data   = i_bus.write_data;
  assign i_bus_write_enable = i_bus.write_enable;
  assign i_bus.read_data    = i_bus_read_data;

  assign d_bus_address      = d_bus.address;
  assign d_bus_write_data   = d_bus.write_data;
  assign d_bus_write_enable = d_bus.write_enable;
  assign d_bus.read_data    = d_bus_read_data;

  utoss_riscv #( .BOOT_ADDR ( BOOT_ADDR ) ) u_core
    ( .clk   ( clk            )
    , .reset ( reset          )
    , .d_bus ( d_bus.consumer )
    , .i_bus ( i_bus.consumer )
    );
endmodule}
close $fh

set bridge_sv "$out_dir/utoss_riscv_bridge.sv"
set fh [open $bridge_sv w]
puts $fh {`include "src/interfaces/mem_bus.svh"

module utoss_riscv
 #( parameter [31:0] BOOT_ADDR = 32'd0 )
  ( input  wire      clk
  , input  wire      reset
  , mem_bus.consumer d_bus
  , mem_bus.consumer i_bus
  );

  utoss_riscv_elab u_core
    ( .clk                ( clk                )
    , .reset              ( reset              )
    , .i_bus_address      ( i_bus.address      )
    , .i_bus_write_data   ( i_bus.write_data   )
    , .i_bus_write_enable ( i_bus.write_enable )
    , .i_bus_read_data    ( i_bus.read_data    )
    , .d_bus_address      ( d_bus.address      )
    , .d_bus_write_data   ( d_bus.write_data   )
    , .d_bus_write_enable ( d_bus.write_enable )
    , .d_bus_read_data    ( d_bus.read_data    )
    );
endmodule}
close $fh

# --------------------------------------------------------------------------------------------------
# 2. Elaborate src/**/*.sv with yosys-slang
# --------------------------------------------------------------------------------------------------
set macro_args [list "-DUTOSS_RISCV_SYNTHESIS"]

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

plugin -i slang
yosys -import

set slang_cmd [list read_slang --top utoss_riscv_flat --best-effort-hierarchy --single-unit --compat vcs \
	--unroll-limit 10000]

foreach m $macro_args {
	lappend slang_cmd $m
}

lappend slang_cmd \
	"-I$base_dir" \
	"-I$base_dir/src/headers" \
	"-I$base_dir/src/interfaces" \
	"-I$base_dir/src/ext/b" \
	"-I$base_dir/src/ext/m" \
	"-I$base_dir/src/ext/zicsr" \
	"-I$base_dir/src/ext/zicond"

set src_files [lsort [split [exec find "$base_dir/src" -name "*.sv"] "\n"]]
foreach f $src_files {
	if {$f ne ""} {
		lappend slang_cmd $f
	}
}
lappend slang_cmd $flat_shim

puts "Running: $slang_cmd"
eval $slang_cmd

hierarchy -check -top utoss_riscv_flat
yosys proc
opt_clean

# Strip the extra `utoss_riscv_flat` wrapper so `utoss_riscv_elab` is the core
# directly, and normalize yosys-slang `$...` module names to clean Verilog
# identifiers so Quartus Fitter reports stay concise and readable.
delete utoss_riscv_flat

set core_mod "utoss_riscv\$utoss_riscv_flat.u_core"
yosys rename $core_mod utoss_riscv_elab

# Rename flattened interface ports on utoss_riscv_elab to unescaped identifiers
yosys cd utoss_riscv_elab
foreach bus {i_bus d_bus} {
	foreach sig {address write_data write_enable read_data} {
		yosys rename "${bus}.${sig}" "${bus}_${sig}"
	}
}
yosys cd ..

# Shorten remaining `ModName$utoss_riscv_flat.u_core.<path>` module names:
#   - unique base names become plain `ModName` (e.g. `ALU`, `decode_stage`)
#   - duplicate parameterized instances become `ModName__<leaf_inst>`
tee -q -o "$out_dir/_mods.txt" ls
set mod_fh [open "$out_dir/_mods.txt" r]
set raw_mods {}
while {[gets $mod_fh line] >= 0} {
	set s [string trim $line]
	if {$s eq "" || [string match "*modules:*" $s]} {
		continue
	}
	if {[string first "\$" $s] >= 0} {
		lappend raw_mods $s
	}
}
close $mod_fh
file delete -force "$out_dir/_mods.txt"

array set base_counts {}
foreach m $raw_mods {
	set base [lindex [split $m "\$"] 0]
	if {[info exists base_counts($base)]} {
		incr base_counts($base)
	} else {
		set base_counts($base) 1
	}
}

array set used_names {utoss_riscv 1 utoss_riscv_elab 1}
foreach m $raw_mods {
	set parts [split $m "\$"]
	set base [lindex $parts 0]
	set inst_path [lindex $parts 1]
	regsub {^utoss_riscv_flat\.u_core\.} $inst_path "" rel_path
	regsub -all {[^A-Za-z0-9_]} $rel_path "_" rel_clean
	if {$base_counts($base) == 1 && ![info exists used_names($base)]} {
		set clean_name $base
	} else {
		set clean_name "${base}__${rel_clean}"
		set idx 2
		while {[info exists used_names($clean_name)]} {
			set clean_name "${base}__${rel_clean}_${idx}"
			incr idx
		}
	}
	set used_names($clean_name) 1
	yosys rename $m $clean_name
	yosys chtype -set $clean_name "t:$m"
}

hierarchy -check -top utoss_riscv_elab
write_verilog -noattr "$out_dir/utoss_riscv_elab.v"
