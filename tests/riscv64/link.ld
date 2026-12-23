ENTRY(boot)
SECTIONS {
  . = 0x80000000;
  .text : { *(.text.boot) *(.text*) }
  .rodata : { *(.rodata*) *(.srodata*) }
  . = ALIGN(16);
  .got : { *(.got*) }
  . = ALIGN(64);
  .tdata : { __tdata = .; *(.tdata*) }
  .tbss : { *(.tbss*) }
  . += SIZEOF(.tbss);
  .data : { *(.data*) *(.sdata*) }
  .bss : { *(.bss*) *(.sbss*) *(COMMON) }
  . = ALIGN(16);
  . += 0x400000;
  stack_top = .;
}
