/* The program's own layout: text at the program's base, read-only after it,
   data and bss after that, every part page-aligned so the loader can set them
   down one after another the way the tables expect. */
ENTRY(_start)
PHDRS { text PT_LOAD FLAGS(5); ro PT_LOAD FLAGS(4); data PT_LOAD FLAGS(6); }
SECTIONS {
  . = 0x4000000000;
  .text : { *(.text .text.*) *(.ltext .ltext.*) } :text
  __text_end = .;
  .rodata ALIGN(4096) : { *(.rodata .rodata.*) } :ro
  .lrodata : { *(.lrodata .lrodata.*) *(.blood_blame) } :ro
  . = ALIGN(4096);
  .data.rel.ro ALIGN(4096) : { *(.data.rel.ro .data.rel.ro.*) } :data
  .data : { *(.data .data.*) *(.ldata .ldata.*) *(.got .got.*) } :data
  .tdata ALIGN(64) : { __tdata_start = .; *(.tdata .tdata.*) } :data
  .tbss : { *(.tbss .tbss.*) } :data
  .bss : { *(.bss .bss.*) *(.lbss .lbss.*) *(COMMON) } :data
  __data_end = .;
  __tdata_size = SIZEOF(.tdata);
  __tls_size = ALIGN(ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata), 64);
  /* The linker resolves the thread-local symbols of this script (no PT_TLS
     segment) against the unaligned end of the block, so the thread pointer has
     to stand there: the aligned size would shift every TLS access by the
     padding, and the initial values of .tdata (the runtime's budgets) would
     never reach the slots read. */
  __tls_raw_size = ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata);
  /DISCARD/ : { *(.comment .note*) *(.eh_frame .eh_frame.*) }
}