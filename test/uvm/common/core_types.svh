// Architectural events published by the core monitors.

typedef struct packed {
  logic [4:0] rd;
  logic [31:0] data;
} register_write_t;

typedef struct packed {
  logic [31:0] address;
  logic [3:0] mask;
  logic [31:0] data;
} memory_write_t;

typedef struct packed {
  logic epc_enable;
  logic [31:0] epc;
  logic cause_enable;
  logic [31:0] cause;
  logic [1:0] pc_src;
  logic [31:0] mtvec;
  logic [31:0] pc_next;
} trap_event_t;

// One cycle in which the hazard unit stalled fetch or decode.
typedef struct packed {
  logic stall_f;
  logic stall_d;
} stall_event_t;
