/* Where things are in a Game Boy Advance: the cartridge, and the 32 KB that are fast. */
MEMORY {
    cartridge (rx) : ORIGIN = 0x08000000, LENGTH = 32M
    fast (rwx) : ORIGIN = 0x03000000, LENGTH = 32K
}
ENTRY(_start)
SECTIONS {
    .text : { KEEP(*(.header)) *(.text*) *(.rodata*) *(.data.rel.ro*) } > cartridge
    /* Variables. start.s puts there what those in .data are at first, which is in the cartridge, and zeros in .bss. */
    .data : ALIGN(4) { data_start = .; *(.data*) . = ALIGN(4); data_end = .; } > fast AT > cartridge
    data_kept = LOADADDR(.data);
    .bss (NOLOAD) : ALIGN(4) { *(.bss*) *(COMMON) . = ALIGN(4); bss_end = .; } > fast
    /* The names, which are not on the cartridge. Any other section is an error (tools/gba.py). */
    .symtab 0 : { *(.symtab) }
    .strtab 0 : { *(.strtab) }
    .shstrtab 0 : { *(.shstrtab) }
    /DISCARD/ : { *(.ARM.attributes) *(.ARM.exidx*) *(.comment) *(.note*) *(.debug*) }
}
/* The stack comes down from 0x03007f00 to meet them. */
ASSERT(bss_end <= 0x03006000, "the variables take more than 24 KB, which leaves less than 8 KB for the stack")
