/* Where things are in a Game Boy Advance: the cartridge, and the 32 KB that are fast. */
MEMORY {
    cartridge (rx) : ORIGIN = 0x08000000, LENGTH = 32M
    fast (rwx) : ORIGIN = 0x03000000, LENGTH = 32K
}
ENTRY(_start)
SECTIONS {
    .text : { KEEP(*(.header)) *(.text*) *(.rodata*) } > cartridge
    .data : { *(.data*) } > fast AT > cartridge
    .bss (NOLOAD) : { *(.bss*) *(COMMON) } > fast
    /DISCARD/ : { *(.ARM.attributes) *(.comment) }
}
ASSERT(SIZEOF(.data) == 0, "start.s does not copy data from the cartridge yet")
ASSERT(SIZEOF(.bss) == 0, "start.s does not clear memory yet")
