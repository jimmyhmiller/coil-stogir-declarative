"""Generate both public APIs from expanded CIR descriptors and Coil's C header."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
C_TYPES = {"int8_t": "i8", "uint8_t": "u8", "uint16_t": "u16", "uint32_t": "u32",
           "int64_t": "i64", "uint64_t": "u64", "bool": "bool", "void": "()"}
C_KEYWORDS = set("""auto break case char const continue default do double else enum extern float
for goto if inline int long register restrict return short signed sizeof static struct switch typedef
union unsigned void volatile while bool true false thread_local""".split())
RUST_KEYWORDS = set("""as break const continue crate else enum extern false fn for if impl in let loop
match mod move mut pub ref return self Self static struct super trait true type unsafe use where while
async await dyn try yield abstract become box do final macro override priv typeof unsized virtual""".split())


def rust_abi(header: str) -> str:
    """Translate just the records, opaque pointers and prototypes in --emit-header.

    Fail on any other declaration. The Rust crate never maintains a second
    list of offsets, parameters or return types.
    """
    names = set(re.findall(r"^typedef struct (\w+) \1;$", header, re.M))
    records = set(re.findall(r"^struct (\w+) \{$", header, re.M))

    def ty(spelling: str) -> str:
        name = spelling.strip()
        if name.endswith("*"):
            return "*mut " + ty(name[:-1])
        if name in names:
            return name
        return C_TYPES[name]

    result = ["// Generated from the native library's C ABI."]
    for name in sorted(names - records):
        result.append(f"#[repr(C)] pub struct {name} {{ _private: [u8; 0] }}")
    prototypes = []
    lines = iter(header.splitlines())
    for line in lines:
        if (not line or line.startswith(("#", "/*", "typedef struct ")) or
                line in ('extern "C" {', "}")):
            continue
        if m := re.fullmatch(r"struct (\w+) \{", line):
            name = m[1]
            result.append("#[repr(C)]")
            traits = "Copy, Clone, Debug"
            if name in ("CirValue", "CirBlock", "CirSymbol"):
                traits += ", Eq, PartialEq, Hash"
            result.extend([f"#[derive({traits})]", f"pub struct {name} {{"])
            for member in lines:
                if member == "};":
                    break
                decl = re.fullmatch(r"\s*(.+[ *])(\w+);", member)
                if not decl:
                    raise ValueError(f"unsupported C member {member}")
                result.append(f"    pub(super) {decl[2]}: {ty(decl[1])},")
            result.append("}")
        elif m := re.fullmatch(r"(.+[ *])(cir_raw_\w+)\((.*)\);", line):
            args = [] if m[3] in ("", "void") else m[3].split(",")
            params = ", ".join(f"a{i}: {ty(arg)}" for i, arg in enumerate(args))
            ret = "" if m[1].strip() == "void" else f" -> {ty(m[1])}"
            prototypes.append(f"    pub(super) fn {m[2]}({params}){ret};")
        else:
            raise ValueError(f"unsupported C declaration {line}")
    return "\n".join([*result, 'unsafe extern "C" {', *prototypes, "}", ""])


def ident(name: str) -> str:
    result = name.replace("-", "_")
    if not re.fullmatch("[a-zA-Z_][a-zA-Z0-9_]*", result):
        raise ValueError(f"invalid client identifier {name!r}")
    return result


def camel(name: str) -> str:
    return "".join(part.capitalize() for part in ident(name).split("_"))


@dataclass(frozen=True)
class Param:
    name: str
    c_type: str
    rust_type: str
    optional: bool = False

    def var(self, rust: bool) -> str:
        name = ident(self.name)
        if name in ("signed", "volatile") and not rust:
            return "is_" + name
        if name in (RUST_KEYWORDS if rust else C_KEYWORDS) or name == "builder":
            return name + "_"
        return name

    def decl(self, rust: bool) -> str:
        return f"{self.var(True)}: {self.rust_type}" if rust else f"{self.c_type} {self.var(False)}"

    def word(self, rust: bool) -> str:
        path = ("options." if self.optional else "") + self.var(rust)
        if self.rust_type == "Symbol":
            return path + ".raw"
        if self.rust_type == "bool":
            return path
        if self.rust_type == "u64":
            return path
        return path + " as u64" if rust else "(uint64_t)" + path


def enum(c: list[str], rust: list[str], name: str, prefix: str, labels: list[tuple[str, int]],
         default: bool = False, wide: bool = False) -> None:
    c.append("enum {" if wide else "typedef enum {")
    traits = "Debug, Copy, Clone, Eq, PartialEq, Hash" + (", Default" if default else "")
    rust.extend(["#[repr(i64)]", f"#[derive({traits})]", f"pub enum {name} {{"])
    for label, number in labels:
        key = ident(label).upper()
        c.append(f"    CIR_{prefix}{key} = {number},")
        if default and number == 0:
            rust.append("    #[default]")
        variant = key if name == "Type" else camel(label)
        rust.append(f"    {variant} = {number},")
    c.append("};\ntypedef int64_t CirType;\n" if wide else f"}} Cir{name};\n")
    rust.append("}\n")


def describe(op: dict, types: dict[int, str]) -> str:
    def allowed(mask):
        return "|".join(ty for i, ty in types.items() if mask & (1 << i)) or "value"

    def value(v):
        if v["like"] >= 0:
            return op["operands"][v["like"]]["name"]
        return allowed(v["mask"])

    args = []
    for operand in op["operands"]:
        producer = (" from " + operand["producer"]) if operand["producer"] else ""
        args.append(f"{operand['name']}: {value(operand)}{producer}")
    for f in op["fields"]:
        info = f["name"]
        if f["labels"]:
            info += " in {" + ", ".join(f["labels"]) + "}"
        elif f["high"] >= 0:
            info += (" power of two" if f["power"] else "") + f" in {f['low']}..={f['high']}"
        elif f["bits"] < 64:
            info += f" ({f['bits']} bits)"
        if f["optional"]:
            info += " = 0"
        args.append(info)
    result = value(op) if op["mask"] or op["result"] < 0 else types[op["result"]]
    if op["role"] == "trap":
        result = "terminator"
    return f"{op['name']}({', '.join(args)}) -> {result}"


def field_type(c: list[str], rust: list[str], op: dict, f: dict) -> Param:
    key, optional = f["name"], f["optional"]
    if f["labels"]:
        name = op["name"]
        if sum(bool(field["labels"]) for field in op["fields"]) > 1:
            name += "-" + key
        enum(c, rust, camel(name), ident(name).upper() + "_",
             [(label, i) for i, label in enumerate(f["labels"])], default=optional)
        return Param(key, "Cir" + camel(name), camel(name), optional)
    if key == "symbol":
        return Param(key, "CirSymbol", "Symbol", optional)
    if f["bits"] == 1 or (f["low"], f["high"]) == (0, 1):
        return Param(key, "bool", "bool", optional)
    if op["role"] == "const":
        return Param(key, "uint64_t", "u64", optional)
    return Param(key, "int64_t", "i64", optional)


def array(ctype: str, values: list[str]) -> str:
    return f"({ctype}[]){{{', '.join(values)}}}" if values else "NULL"


def operation(c: list[str], rust: list[str], op: dict, types: dict[int, str]) -> None:
    """One parameter model determines both signatures and the ABI argument order."""
    key = ident(op["name"])
    method = "constant" if key == "const" else key + "_" if key in RUST_KEYWORDS else key
    opcode = "CIR_OP_" + key.upper()
    variant = "Opcode::" + camel(key)
    docs = describe(op, types)
    ty = Param("ty", "CirType", "Type")
    operands = [Param(x["name"], "CirValue", "Value") for x in op["operands"]]
    fields = [field_type(c, rust, op, f) for f in op["fields"]]
    flags = []
    if op["role"] in ("load", "store"):
        flags.append(Param("volatile", "bool", "bool", True))
    if op["role"] == "store":
        flags.append(Param("shown", "bool", "bool", True))
    opts = [p for p in fields + flags if p.optional]
    opts_name = camel(key) + "Options"
    if opts:
        c.append("typedef struct {")
        rust.extend(["#[derive(Debug, Default, Copy, Clone)]", f"pub struct {opts_name} {{"])
        for p in opts:
            c.append(f"    {p.decl(False)};")
            rust.append(f"    pub {p.decl(True)},")
        c.append(f"}} Cir{opts_name};\n")
        rust.append("}\n")
    void = op["role"] == "trap" or types.get(op["result"]) == "void"
    explicit = not void and op["result"] < 0 and op["like"] < 0
    enums = [p for p, f in zip(fields, op["fields"]) if f["labels"] and not p.optional]
    rest = [p for p in fields if not p.optional and p not in enums]
    args = [*([ty] if explicit else []), *enums, *operands, *rest]
    c_ret, rs_ret = ("void", "()") if void else ("CirValue", "Value")
    c_return = "" if void else "return "
    signature = [*args, *([Param("options", "Cir" + opts_name, opts_name)] if opts else [])]
    suffix = "_with" if opts else ""
    if op["result"] >= 0 and op["mask"]:
        suffix += "_as"
        signature.insert(0, ty)
    for lang in (False, True):
        names = [p.var(lang) for p in signature]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate signature parameter in {op['name']}")
    typed = ty in signature
    c_ty, rs_ty = ("ty", "ty as i64") if typed else ("-1", "-1")
    c_args = [p.var(False) for p in operands]
    rs_args = [p.var(True) for p in operands]
    c_fields = [p.word(False) for p in fields]
    rs_fields = [p.word(True) if p.rust_type != "bool" else p.word(True) + " as u64" for p in fields]
    c_flags = [p.word(False) for p in flags] + ["false"] * (2 - len(flags))
    rs_flags = [p.word(True) for p in flags] + ["false"] * (2 - len(flags))

    def begin(suffix, params):
        c_params = ", ".join(["CirBuilder *builder"] + [p.decl(False) for p in params])
        rs_params = ", ".join(["&mut self"] + [p.decl(True) for p in params])
        c.extend([f"/* {docs} */", f"static inline {c_ret} cir_{key}{suffix}({c_params}) {{"])
        rust.extend(["impl Builder {", f"    /// `{docs}`",
                     f"    pub fn {method}{suffix}({rs_params}) -> Result<{rs_ret}> {{"])

    def end():
        c.append("}\n")
        rust.extend(["    }", "}\n"])

    begin(suffix, signature)
    c.append(f"    {c_return}cir_raw_emit(builder, {opcode}, {c_ty}, {array('CirValue', c_args)}, {len(operands)},")
    c.append(f"        {array('uint64_t', c_fields)}, {len(fields)}, {', '.join(c_flags)}, (CirValue){{0}});")
    discard = ".map(|_| ())" if void else ""
    rust.append(f"        self.emit({variant}, {rs_ty}, &[{', '.join(rs_args)}], &[{', '.join(rs_fields)}],")
    rust.append(f"                  [{', '.join(rs_flags)}], None){discard}")
    end()
    if suffix:
        begin("", args)
        c_values = [p.var(False) for p in args]
        rs_values = [p.var(True) for p in args]
        if typed and not explicit:
            default = types[op["result"]].upper()
            c_values.insert(0, "CIR_" + default)
            rs_values.insert(0, "Type::" + default)
        if opts:
            c_values.append(f"(Cir{opts_name}){{0}}")
            rs_values.append(f"{opts_name}::default()")
        c.append(f"    {c_return}cir_{key}{suffix}({', '.join(['builder', *c_values])});")
        rust.append(f"        self.{method}{suffix}({', '.join(rs_values)})")
        end()


def generate(schema: dict, abi: str, dest: Path, builder: dict, interface: dict | None = None) -> None:
    from interface import Interface
    schema_id = int(schema["schema_id"], 16)
    types = {t["id"]: t["name"] for t in schema["types"]}
    ops = schema["operations"]
    c = ["/* Generated by clients/build.py. Edit cir/cir.ops to change the instruction set. */", abi]
    c.append(f"#define CIR_SCHEMA_ID UINT64_C(0x{schema_id:x})")
    rust = ["// Generated from cir/cir.ops.", f"const SCHEMA_ID: u64 = 0x{schema_id:x};"]
    enum(c, rust, "Type", "", [(name, i) for i, name in types.items()], wide=True)
    rust.append("pub use Type::*;\n")
    enum(c, rust, "Opcode", "OP_", [(op["name"], op["id"]) for op in ops])
    c.append("#include <stddef.h>\n")
    for op in ops:
        if op["role"] in ("result", "block-param", "call", "tailcall", "jump", "branch",
                          "switch", "return") or op["name"] == "said":
            continue  # supplied by the structural builders
        if op["arity"] < 0:
            raise ValueError(f"{op['name']} needs a variadic builder")
        operation(c, rust, op, types)
    # Before what is written by hand, which uses it.
    c.append(Interface(builder).c())
    rust.append(Interface(builder).rust())
    c.append((HERE / "c" / "api.h").read_text())
    if interface:
        c.append(Interface(interface).c())
        (dest / "module.rs").write_text("// Generated from cir/module.client.\n" + Interface(interface).rust())
    (dest / "cir.h").write_text("\n".join(c))
    (dest / "abi.rs").write_text(rust_abi(abi))
    (dest / "ops.rs").write_text("\n".join(rust))
