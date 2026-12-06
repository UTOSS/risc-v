// One program run on the core: memory image, seed registers, the events
// expected from it, and how to detect that it has finished.

class core_program_item extends uvm_sequence_item;
  bit [31:0] words[0:1023];
  bit [1023:0] word_valid;
  bit [31:0] seed_regs[0:31];
  bit [31:0] seed_valid;
  register_write_t expected_writes[0:31];
  trap_event_t expected_traps[0:0];
  int unsigned expected_write_count;
  int unsigned expected_trap_count;
  int unsigned completion_rd;      // the program is done when x<completion_rd> ...
  bit [31:0] completion_data;      // ... is written with this value
  int unsigned timeout_cycles;
  int unsigned drain_cycles;       // cycles to keep observing after completion
  int unsigned min_stall_cycles;   // > 0: the program must cause pipeline stalls
  bit completed;
  int unsigned elapsed_cycles;
  bit [31:0] handler;
  bit [31:0] ecall_pc;
  int unsigned mode;

  `uvm_object_utils(core_program_item)

  function new(string name = "core_program_item");
    super.new(name);
    expected_write_count = 0;
    expected_trap_count = 0;
    completion_rd = 31;
    completion_data = 1;
    timeout_cycles = 160;
    drain_cycles = 12;
    min_stall_cycles = 0;
    completed = 0;
    elapsed_cycles = 0;
    word_valid = '0;
    seed_valid = '0;
  endfunction

  function void put_word(int unsigned index, bit [31:0] value);
    if (index >= 1024) `uvm_fatal("BAD_PROGRAM", "program word outside 1K memory")
    words[index] = value;
    word_valid[index] = 1'b1;
  endfunction

  function void add_expected_write(int unsigned rd, bit [31:0] data);
    if (expected_write_count >= $size(expected_writes)) `uvm_fatal("BAD_PROGRAM", "too many expected writes")
    expected_writes[expected_write_count].rd = rd[4:0];
    expected_writes[expected_write_count].data = data;
    expected_write_count++;
  endfunction

  function void add_seed_reg(int unsigned rd, bit [31:0] data);
    if (rd == 0 || rd >= 32) `uvm_fatal("BAD_SEED", "seed register must be x1..x31")
    seed_regs[rd] = data;
    seed_valid[rd] = 1'b1;
  endfunction
endclass
