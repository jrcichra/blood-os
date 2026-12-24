/* The program's own layout: text at the program's base, read-only after it,
   data and bss after that, every part page-aligned so the loader can set them
   down one after another the way the tables expect. */
ENTRY(_start)
PHDRS { text PT_LOAD FLAGS(5); ro PT_LOAD FLAGS(4); data PT_LOAD FLAGS(6); }
SECTIONS {
  . = 0x4000000000;
  .text : { *(.text .text.*) *(.ltext .ltext.*) } :text
  .rodata ALIGN(4096) : { *(.rodata .rodata.*) } :ro
  .lrodata : { *(.lrodata .lrodata.*) *(.blood_blame) } :ro
  . = ALIGN(4096);
  .data.rel.ro ALIGN(4096) : { *(.data.rel.ro .data.rel.ro.*) } :data
  .data : { *(.data .data.*) *(.ldata .ldata.*) *(.got .got.*) } :data
  .tdata ALIGN(64) : { __tdata_start = .; *(.tdata .tdata.*) } :data
  .tbss : { *(.tbss .tbss.*) } :data
  .bss : { *(.bss .bss.*) *(.lbss .lbss.*) *(COMMON) } :data
  __tdata_size = SIZEOF(.tdata);
  __tls_size = ALIGN(ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata), 64);
  /DISCARD/ : { *(.comment .note*) *(.eh_frame .eh_frame.*) }
}