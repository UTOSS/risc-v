`ifndef TEST_SV_WAVEDROM_SVH
`define TEST_SV_WAVEDROM_SVH

// Lightweight declarative WaveDrom spec macros for standalone SV testbenches.
// Inactive during normal simulation; when invoked with +WAVEDROM_SPEC=<path>,
// writes a JSON extraction spec consumed by scripts/waves/vcd_to_wavedrom.py.

`define WAVEDROM_BEGIN(NAME, ISA_CFG, CLK_SIG, START_CYC, END_CYC, HEAD_TEXT, HSCALE) \
  initial begin: gen_wavedrom_spec                                                    \
    string _wd_spec_path;                                                             \
    string _wd_foot;                                                                  \
    int    _wd_fd;                                                                    \
    bit    _wd_need_comma;                                                            \
    bit    _wd_in_edges;                                                              \
    bit    _wd_edge_comma;                                                            \
    _wd_foot = "";                                                                    \
    if ($value$plusargs("WAVEDROM_SPEC=%s", _wd_spec_path)) begin: wd_emit            \
      _wd_fd = $fopen(_wd_spec_path, "w");                                            \
      if (_wd_fd == 0) begin                                                          \
        $fatal(1, "Failed to open WAVEDROM_SPEC file: %s", _wd_spec_path);            \
      end                                                                             \
      _wd_need_comma = 1'b0;                                                          \
      _wd_in_edges   = 1'b0;                                                          \
      _wd_edge_comma = 1'b0;                                                          \
      $fwrite(_wd_fd, "{\n");                                                         \
      $fwrite(_wd_fd, "  \"target\": \"%s\",\n", NAME);                               \
      $fwrite(_wd_fd, "  \"isa_config\": \"%s\",\n", ISA_CFG);                        \
      $fwrite(_wd_fd, "  \"clock\": \"%s\",\n", CLK_SIG);                             \
      $fwrite(_wd_fd, "  \"cycles\": [%0d, %0d],\n", START_CYC, END_CYC);             \
      $fwrite(_wd_fd, "  \"head\": { \"text\": \"%s\", \"tick\": 0 },\n", HEAD_TEXT); \
      $fwrite(_wd_fd, "  \"config\": { \"hscale\": %0d },\n", HSCALE);                \
      $fwrite(_wd_fd, "  \"lanes\": [\n");

`define WD__SEP                                                                       \
  if (_wd_need_comma) $fwrite(_wd_fd, ",\n");                                         \
  _wd_need_comma = 1'b1;

`define WD_CLK(LABEL)                                                                 \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd, "    { \"name\": \"%s\", \"kind\": \"clock\" }", LABEL);

`define WD_SPACER                                                                     \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd, "    {}");

`define WD_GROUP_BEGIN(TITLE)                                                         \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd, "    [ \"%s\"", TITLE);                                             \
  _wd_need_comma = 1'b1;

`define WD_GROUP_END                                                                  \
  $fwrite(_wd_fd, "\n    ]");                                                         \
  _wd_need_comma = 1'b1;

`define WD_BIT(LABEL, SIG)                                                            \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"bit\" }",              \
    LABEL, SIG);

`define WD_BIT_NODE(LABEL, SIG, NODE_STR)                                             \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"bit\", \"node\": \"%s\" }", \
    LABEL, SIG, NODE_STR);

`define WD_HEX(LABEL, SIG, DIGITS)                                                    \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"hex\", \"digits\": %0d }", \
    LABEL, SIG, DIGITS);

`define WD_HEX_NODE(LABEL, SIG, DIGITS, NODE_STR)                                     \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"hex\", \"digits\": %0d, \"node\": \"%s\" }", \
    LABEL, SIG, DIGITS, NODE_STR);

`define WD_HEX_WHEN_NZ(LABEL, SIG, DIGITS, COND_SIG)                                  \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"hex\", \"digits\": %0d, \"only_when\": { \"signal\": \"%s\", \"not_eq\": 0 } }", \
    LABEL, SIG, DIGITS, COND_SIG);

`define WD_HEX_WHEN_NZ_NODE(LABEL, SIG, DIGITS, COND_SIG, NODE_STR)                   \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"hex\", \"digits\": %0d, \"only_when\": { \"signal\": \"%s\", \"not_eq\": 0 }, \"node\": \"%s\" }", \
    LABEL, SIG, DIGITS, COND_SIG, NODE_STR);

`define WD_ENUM(LABEL, SIG, ENUM_JSON)                                                \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"enum\", \"enum\": %s }", \
    LABEL, SIG, ENUM_JSON);

`define WD_ENUM_NODE(LABEL, SIG, ENUM_JSON, NODE_STR)                                 \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"enum\", \"enum\": %s, \"node\": \"%s\" }", \
    LABEL, SIG, ENUM_JSON, NODE_STR);

`define WD_INSTR(LABEL, SIG)                                                          \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"instr\" }",            \
    LABEL, SIG);

`define WD_INSTR_NODE(LABEL, SIG, NODE_STR)                                           \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"instr\", \"node\": \"%s\" }", \
    LABEL, SIG, NODE_STR);

`define WD_INSTR_FLUSH(LABEL, SIG, FLUSH_SIG, FLUSH_LBL)                              \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"instr\", \"flushed_when\": { \"signal\": \"%s\", \"eq\": 1 }, \"flushed_label\": \"%s\" }", \
    LABEL, SIG, FLUSH_SIG, FLUSH_LBL);

`define WD_INSTR_FLUSH_NODE(LABEL, SIG, FLUSH_SIG, FLUSH_LBL, NODE_STR)               \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"signal\": \"%s\", \"format\": \"instr\", \"flushed_when\": { \"signal\": \"%s\", \"eq\": 1 }, \"flushed_label\": \"%s\", \"node\": \"%s\" }", \
    LABEL, SIG, FLUSH_SIG, FLUSH_LBL, NODE_STR);

`define WD_PIPE_INSTR(LABEL, PREV_SIG, FLUSH_SIG, STALL_SIG, RST_SIG, FLUSH_LBL)      \
  `WD__SEP                                                                            \
  $fwrite(_wd_fd,                                                                     \
    "    { \"name\": \"%s\", \"format\": \"pipe_stage_instr\", \"prev_stage_signal\": \"%s\", \"flush_signal\": \"%s\", \"stall_signal\": \"%s\", \"reset_signal\": \"%s\", \"flushed_label\": \"%s\" }", \
    LABEL, PREV_SIG, FLUSH_SIG, STALL_SIG, RST_SIG, FLUSH_LBL);

`define WD_EDGE(EDGE_SPEC)                                                            \
  if (!_wd_in_edges) begin                                                            \
    $fwrite(_wd_fd, "\n  ],\n  \"edge\": [\n");                                       \
    _wd_in_edges = 1'b1;                                                              \
  end                                                                                 \
  if (_wd_edge_comma) $fwrite(_wd_fd, ",\n");                                         \
  _wd_edge_comma = 1'b1;                                                              \
  $fwrite(_wd_fd, "    \"%s\"", EDGE_SPEC);

`define WD_FOOT(FOOT_TEXT)                                                            \
  _wd_foot = FOOT_TEXT;

`define WAVEDROM_END                                                                  \
      $fwrite(_wd_fd, "\n  ]");                                                       \
      if (_wd_foot != "") begin                                                       \
        $fwrite(_wd_fd, ",\n  \"foot\": { \"text\": \"%s\" }", _wd_foot);             \
      end                                                                             \
      $fwrite(_wd_fd, "\n}\n");                                                       \
      $fclose(_wd_fd);                                                                \
    end                                                                               \
  end

`endif
