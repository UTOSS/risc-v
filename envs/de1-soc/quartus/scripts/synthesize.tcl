package require ::quartus::project
package require ::quartus::flow


if {[info exists ::env(QUARTUS_PROJECT_NAME)] && $::env(QUARTUS_PROJECT_NAME) ne ""} {
	set project_name $::env(QUARTUS_PROJECT_NAME)
} else {
	error "need QUARTUS_PROJECT_NAME environment variable"
}

if {[info exists ::env(UTOSS_RISCV_CONFIG)] && $::env(UTOSS_RISCV_CONFIG) ne ""} {
	set utoss_riscv_config $::env(UTOSS_RISCV_CONFIG)
} else {
	error "need UTOSS_RISCV_CONFIG environment variable"
}

set pnr_seed 1
if {[info exists ::env(PNR_SEED)] && $::env(PNR_SEED) ne ""} {
	set pnr_seed $::env(PNR_SEED)
}
if {![string is integer -strict $pnr_seed] || $pnr_seed < 1} {
	error "PNR_SEED must be a positive integer, got '$pnr_seed'"
}

set macro_list {}

if {[string first "Zbb" $utoss_riscv_config] >= 0} {
	lappend macro_list UTOSS_RISCV__ENABLE_B_EXT
}

if {[string first "Zicsr" $utoss_riscv_config] >= 0} {
	lappend macro_list UTOSS_RISCV__ENABLE_ZICSR_EXT
}

if {[string first "Zicond" $utoss_riscv_config] >= 0} {
	lappend macro_list UTOSS_RISCV__ENABLE_ZICOND_EXT
}

if {[string first "M" $utoss_riscv_config] >= 0} {
	lappend macro_list UTOSS_RISCV__ENABLE_M_EXT
}

# the compiler stages (quartus_map, quartus_fit, ...) run as separate processes that read the
# assignments from the .qsf on disk, so the macros must be exported to it; otherwise they are only
# set in this process and silently ignored (every config would synthesize as plain RV32I). the .qsf
# is restored afterwards so the config macros do not leak into the checked-in project file.
set qsf_file "$project_name.qsf"
set qsf_backup "$project_name.qsf.orig"
file copy -force $qsf_file $qsf_backup

project_open $project_name

foreach macro $macro_list {
	post_message "setting $macro"
	set_global_assignment -name VERILOG_MACRO $macro
}

post_message "setting SEED=$pnr_seed"
set_global_assignment -name SEED $pnr_seed

set flow_failed [catch {execute_flow -compile} flow_result]
project_close
file copy -force $qsf_backup $qsf_file
file delete -force $qsf_backup

if {$flow_failed} {
	error $flow_result
}
