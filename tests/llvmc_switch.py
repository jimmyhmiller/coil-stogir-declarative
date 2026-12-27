#!/usr/bin/env python3
"""What the LLVM-C library says of a switch's cases. python3 tests/llvmc_switch.py LIBRARY: Stogir's, or LLVM's own, which has to say the same."""
import ctypes
import subprocess
import sys

library = ctypes.CDLL(sys.argv[1])


def call(name, *arguments, gives=ctypes.c_void_p):
    function = getattr(library, name)
    function.restype = gives
    return function(*[ctypes.c_void_p(a) if isinstance(a, int) and a > 0xFFFFFFFF else a for a in arguments])


context = call("LLVMContextCreate")
module = call("LLVMModuleCreateWithNameInContext", b"switch", context)
i64 = call("LLVMInt64TypeInContext", context)
takes = (ctypes.c_void_p * 1)(i64)
function = call("LLVMAddFunction", module, b"f", call("LLVMFunctionType", i64, takes, 1, 0))
blocks = [call("LLVMAppendBasicBlockInContext", context, function, name) for name in (b"entry", b"otherwise", b"a", b"b", b"c")]
builder = call("LLVMCreateBuilderInContext", context)
call("LLVMPositionBuilderAtEnd", builder, blocks[0], gives=None)
switch = call("LLVMBuildSwitch", builder, call("LLVMGetParam", function, 0), blocks[1], 3)
for value, block in zip((70, 80, 90), blocks[2:]):
    call("LLVMAddCase", switch, call("LLVMConstInt", i64, ctypes.c_ulonglong(value), 0), block, gives=None)

if len(sys.argv) > 2:  # a case there is none of
    call("LLVMGetSwitchCaseValue", switch, int(sys.argv[2]))
    sys.exit(0)

cases = lambda: [call("LLVMConstIntGetZExtValue", call("LLVMGetSwitchCaseValue", switch, at), gives=ctypes.c_ulonglong) for at in (1, 2, 3)]
assert call("LLVMGetNumSuccessors", switch, gives=ctypes.c_uint) == 4
assert [call("LLVMGetSuccessor", switch, at) for at in range(4)] == blocks[1:]
assert cases() == [70, 80, 90], cases()
call("LLVMSetSwitchCaseValue", switch, 2, call("LLVMConstInt", i64, ctypes.c_ulonglong(85), 0), gives=None)
assert cases() == [70, 85, 90], cases()
# LLVM itself only asserts it, so this is asked of ours alone.
if "llvm-c-sdk" in sys.argv[1]:
    for at in ("0", "4"):
        ended = subprocess.run([sys.executable, __file__, sys.argv[1], at], capture_output=True, text=True)
        assert ended.returncode != 0 and "has no case at successor" in ended.stdout + ended.stderr, (at, ended)
print("ok   a switch's cases are told by its successors")
