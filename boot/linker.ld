ENTRY(_start)
PHDRS { all PT_LOAD FLAGS(7); tls PT_TLS; }
SECTIONS {
  . = 1M;
  .text : { KEEP(*(.multiboot)) *(.text.boot) *(.text .text.*) } :all
  .rodata : { *(.rodata .rodata.*) } :all
  .eh_frame : { *(.eh_frame .eh_frame.*) } :all
  .data.rel.ro : { *(.data.rel.ro .data.rel.ro.*) } :all
  .got : { *(.got .got.plt) } :all
  .data : { *(.data .data.*) } :all
  .tdata : ALIGN(64) { __tdata_start = .; *(.tdata .tdata.*) } :all :tls
  .tbss : { *(.tbss .tbss.*) } :all :tls
  __tdata_size = SIZEOF(.tdata);
  __tls_size = ALIGN(ADDR(.tbss) + SIZEOF(.tbss) - ADDR(.tdata), 64);
  .bss : ALIGN(4096) { *(.bss .bss.*) *(COMMON) } :all
  __kernel_end = ALIGN(4096);
  /DISCARD/ : { *(.comment .note*) }
}
