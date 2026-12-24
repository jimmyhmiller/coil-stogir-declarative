// Calls the functions of arm-reach.cir (tools/arm.py), which do what takes ARM or Thumb more than one instruction to
// reach: the address of a function, or a number, called last; and memory farther from an address than one instruction
// adds. 0 if all is right, or the number of what is not.
long long last_by_address(long long), last_by_number(long long), far_load(char *, int);
void far_store(char *, int, long long);
long long callee(long long x) { return x * 3 + 1; }
// The linker puts it at 0x4000000.
__attribute__((section(".known"), used)) long long known(long long x) { return x + 2; }
static char memory[70001] __attribute__((aligned(4)));

int check(void) {
  if (last_by_address(0x100000001ll) != 0x300000004ll) return 1;
  if (last_by_number(0x1ffffffffll) != 0x200000001ll) return 2;
  far_store(memory, 0, 0x12345678);
  if (*(int *)(memory + 300) != 0x12345678 || *(unsigned short *)(memory + 1026) != 0x5678 || memory[70000] != 0x78) return 3;
  for (int i = 0; i < 70000; i++)
    if (memory[i] && !(i >= 300 && i < 304) && !(i >= 1026 && i < 1028)) return 4;
  if (far_load(memory, 0) != 0x12345678 + 0x5678 + 0x78) return 5;
  return 0;
}
