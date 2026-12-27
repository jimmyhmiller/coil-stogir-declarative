"""The C header and the Rust bindings of what a .client file describes, from its JSON (lang/client.coil).

Nothing here knows any one function or record. The C records have the layout of the library's own,
since both are made from the same description, whose identity `new` handles check as they are made.
"""
from __future__ import annotations

import re

from generate import C_KEYWORDS, RUST_KEYWORDS, camel, ident

C_SCALARS = {"i64": "int64_t", "u64": "uint64_t", "u32": "uint32_t", "u16": "uint16_t", "bool": "bool", "size": "int64_t",
             "address": "uintptr_t", "Type": "CirType", "text": "const char *"}
RUST_SCALARS = {"i64": "i64", "u64": "u64", "u32": "u32", "u16": "u16", "bool": "bool", "size": "usize",
                "address": "usize", "Type": "Type"}


def var(name: str, rust: bool) -> str:
    name = ident(name)
    return name + "_" if name in (RUST_KEYWORDS if rust else C_KEYWORDS) else name


class Interface:
    def __init__(self, said: dict) -> None:
        self.said = said
        self.enums = {x["name"]: x for x in said["enums"]}
        self.records = {x["name"]: x for x in said["records"]}
        self.handles = {x["name"]: x for x in said["handles"]}

    def words(self, name: str) -> bool:
        return name in self.enums and self.enums[name]["words"]

    def plain(self, fn: dict) -> bool:
        """An entry point as it is, whose mistakes stay with the handle that is given it."""
        return not fn["new"] and bool(self.handles.get(fn["params"][0]["type"], {}).get("given"))

    # ------------------------------------------------------------------ C

    def c_type(self, name: str) -> str:
        if name in C_SCALARS:
            return C_SCALARS[name]
        return "const char *" if self.words(name) else "Cir" + name

    def c_decl(self, name: str, field: str) -> str:
        ty = self.c_type(name)
        return f"{ty}{'' if ty.endswith('*') else ' '}{var(field, False)}"

    @staticmethod
    def c_doc(text: str, indent: str = "") -> list[str]:
        return [f"{indent}/* {' '.join(text.split())} */"] if text else []

    def c_value(self, value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        return '"' + value + '"' if isinstance(value, str) else str(value)

    def c_record(self, out: list[str], r: dict) -> None:
        name = r["name"]
        out.extend([*self.c_doc(r["doc"]), "typedef struct {"])
        for f in r["fields"]:
            out.extend(self.c_doc(f["doc"], "    "))
            if self.words(f["type"]):
                out.extend(self.c_doc("One of " + ", ".join(repr(c["value"]).replace("'", '"')
                                                             for c in self.enums[f["type"]]["choices"]), "    "))
            out.append(f"    {self.c_decl(f['type'], f['name'])};")
        out.append(f"}} Cir{name};\n")
        if not r["needs"] and not any("default" in f or self.made(f["type"]) for f in r["fields"]):
            return  # {0} says nothing, which is what it begins as.
        params = [self.c_decl(f["type"], f["name"]) for f in r["fields"] if f["name"] in r["needs"]]
        out.append(f"static inline Cir{name} cir_{snake(name)}({', '.join(params) or 'void'}) {{")
        out.append(f"    Cir{name} it = {{0}};")
        for f in r["fields"]:
            key = var(f["name"], False)
            if f["name"] in r["needs"]:
                out.append(f"    it.{key} = {key};")
            elif self.made(f["type"]):
                out.append(f"    it.{key} = cir_{snake(f['type'])}();")
            elif "default" in f:
                out.append(f"    it.{key} = {self.c_value(f['default'])};")
        out.extend(["    return it;", "}\n"])

    def made(self, name: str) -> bool:
        """A record that begins as something else than nothing."""
        return name in self.records and any("default" in f for f in self.records[name]["fields"])

    def c_function(self, out: list[str], fn: dict) -> None:
        params, args = [], []
        for p in fn["params"]:
            ty, key = p["type"], var(p["name"], False)
            handle = self.handles.get(ty)
            if ty == "bytes":
                params += [f"const void *{key}", "size_t size"]
                args += [f"(uint8_t *){key}", "(int64_t)size"]
            elif p["list"]:
                if handle:
                    raw = handle["given"] or "Cir" + ty
                    params.append(f"Cir{ty} *const *{key}")
                    args.append(f"({raw} **){key}")
                else:
                    raw = "CirRaw" + ty if ty in self.records else "int64_t"
                    params.append(f"const {self.c_type(ty)} *{key}")
                    args.append(f"({raw} *){key}")
                params.append(f"size_t {key}_count")
                args.append(f"(int64_t){key}_count")
            elif handle:
                params.append(f"Cir{ty} *{key}")
                args.append(f"({handle['given']} *){key}" if handle["given"] else key)
            elif ty in self.records:
                params.append(f"Cir{ty} {key}")
                args.append(f"(CirRaw{ty} *)&{key}")
            else:
                params.append(self.c_decl(ty, p["name"]))
                args.append(f"(int8_t *){key}" if self.c_type(ty).endswith("*") else key)
        if fn["options"]:
            params.append(f"Cir{fn['options']} options")
            args.append(f"(CirRaw{fn['options']} *)&options")
        name, gives = ident(fn["name"]), fn["gives"]
        raw = "cir_raw_" + name
        out.extend(self.c_doc(fn["doc"]))
        for p in fn["params"]:
            if p.get("takes"):
                out.extend(self.c_doc(f"{var(p['name'], False)} is freed."))
        if fn["new"]:
            if not any(p["type"] in self.handles for p in fn["params"]):
                args.insert(0, "CIR_INTERFACE_ID")
            out.append(f"static inline Cir{gives} *cir_{name}({', '.join([*params, 'CirError *err'])}) {{")
            out.append("    int8_t *why = NULL;")
            out.append(f"    Cir{gives} *it = {raw}({', '.join([*args, '&why'])});")
            out.append("    cir_take_error(why, err);\n    return it;\n}\n")
        elif gives == "bytes":
            stem = name.removesuffix("_bytes")
            out.append(f"static inline const uint8_t *cir_{stem}_data({', '.join(params)}) {{")
            out.append(f"    int64_t size = 0;\n    return {raw}({', '.join([*args, '&size'])});\n}}\n")
            out.append(f"static inline size_t cir_{stem}_size({', '.join(params)}) {{")
            out.append(f"    int64_t size = 0;\n    {raw}({', '.join([*args, '&size'])});\n    return (size_t)size;\n}}\n")
        elif gives in self.records:
            out.append(f"static inline Cir{gives} cir_{name}({', '.join(params)}) {{")
            out.append(f"    return *(const Cir{gives} *)(const void *){raw}({', '.join(args)});\n}}\n")
        else:
            ty = self.c_type(gives) if gives else "void"
            cast = "" if not gives else "return " if gives in self.said["values"] else f"return ({ty})"
            out.append(f"static inline {ty} cir_{name}({', '.join(params)}) {{\n    {cast}{raw}({', '.join(args)});\n}}\n")

    def c(self) -> str:
        out = []
        if any(fn["new"] for fn in self.said["functions"]):
            out = [f"#define CIR_HAS_TARGETS 1\n#define CIR_INTERFACE_ID UINT64_C(0x{self.said['id']})\n",
                   "static inline void cir_take_error(int8_t *why, CirError *err) {",
                   "    cir_copy_message((const char *)why, err);\n    if (why) cir_raw_error_free(why);\n}\n"]
        for e in self.said["enums"]:
            if not e["words"]:
                out.append("enum {")
                out.extend(f"    CIR_{ident(e['name']).upper()}_{ident(c['name']).upper()} = {c['value']}," for c in e["choices"])
                out.append(f"}};\ntypedef int64_t Cir{e['name']};\n")
        for r in self.said["records"]:
            self.c_record(out, r)
        for h in self.said["handles"]:
            if h["given"]:
                continue
            key = snake(h["name"])
            out.extend(self.c_doc(h["doc"]))
            out.append(f"static inline void cir_{key}_free(Cir{h['name']} *{key}) {{ cir_raw_{key}_free({key}); }}\n")
            if h["keeps"]:
                out.append(f"/* The first mistake, or NULL. It is the {key}'s. */")
                out.append(f"static inline const char *cir_{key}_error(Cir{h['name']} *{key}) {{\n"
                           f"    return (const char *)cir_raw_{key}_error({key});\n}}\n")
        for fn in self.said["functions"]:
            self.c_function(out, fn)
        return "\n".join(out)

    # ------------------------------------------------------------------ Rust

    def borrows(self, name: str) -> bool:
        return name in self.records and any(f["type"] == "text" or self.borrows(f["type"]) for f in self.records[name]["fields"])

    def rust_type(self, name: str, life: str = "'a") -> str:
        if name == "text":
            return f"&{life} str" if life else "&str"
        if self.borrows(name):
            return f"{name}<{life or chr(39) + '_'}>"
        return RUST_SCALARS.get(name, name)

    @staticmethod
    def rust_doc(text: str, indent: str = "") -> list[str]:
        return [f"{indent}/// {' '.join(text.split())}"] if text else []

    def rust_raw(self, name: str, value: str, keep: str = "&mut keep") -> str:
        """A field or an argument as the entry point has it. `keep` has what must last until it returns."""
        if name == "text":
            return f"text({value}, {keep})?"
        if self.words(name):
            return f"text({value}.text(), {keep})?"
        if name in self.records:
            return f"{value}.raw({keep})?"
        if name in self.enums or name in ("size", "Type"):
            return f"{value} as i64"
        return f"{value} as u64" if name == "address" else value

    def rust_enum(self, out: list[str], e: dict) -> None:
        name = e["name"]
        out.append(("" if e["words"] else "#[repr(i64)]\n") + "#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]")
        out.append(f"pub enum {name} {{")
        for i, choice in enumerate(e["choices"]):
            number = "" if e["words"] else f" = {choice['value']}"
            out.append(("    #[default]\n" if (i == 0 if e["words"] else choice["value"] == 0) else "") + f"    {camel(choice['name'])}{number},")
        out.append("}\n")
        if e["words"]:
            out.append(f"impl {name} {{\n    fn text(self) -> &'static str {{\n        match self {{")
            out.extend(f"            Self::{camel(c['name'])} => \"{c['value']}\"," for c in e["choices"])
            out.append("        }\n    }\n}\n")

    def rust_default(self, f: dict) -> str:
        if self.words(f["type"]):
            choice = next(c for c in self.enums[f["type"]]["choices"] if c["value"] == f["default"])
            return f"{f['type']}::{camel(choice['name'])}"
        if "default" not in f:
            return "Default::default()"
        return self.c_value(f["default"])

    def rust_record(self, out: list[str], r: dict) -> None:
        name, fields = r["name"], r["fields"]
        life = "<'a>" if self.borrows(name) else ""
        plain = not self.made(name) and not r["needs"] and not r["told"] and all(f["type"] != "Type" for f in fields)
        out.extend([*self.rust_doc(r["doc"]), f"#[derive(Clone, Copy, Debug{', Default' if plain else ''})]", f"pub struct {name}{life} {{"])
        for f in fields:
            out.extend([*self.rust_doc(f["doc"], "    "), f"    pub {var(f['name'], True)}: {self.rust_type(f['type'])},"])
        out.append("}\n")
        if r["told"]:
            return
        if self.made(name) or r["needs"]:
            params = ", ".join(f"{var(f['name'], True)}: {self.rust_type(f['type'])}" for f in fields if f["name"] in r["needs"])
            values = [var(f["name"], True) + ("" if f["name"] in r["needs"] else ": " + self.rust_default(f)) for f in fields]
            head = f"impl{life} {name}{life} {{\n    pub fn new({params})" if params else f"impl Default for {name} {{\n    fn default()"
            out.append(f"{head} -> Self {{\n        Self {{ {', '.join(values)} }}\n    }}\n}}\n")
        out.append(f"impl{life} {name}{life} {{\n    #[allow(unused_variables)]\n    fn raw(&self, keep: &mut Keep) -> Result<ffi::CirRaw{name}> {{")
        out.append(f"        Ok(ffi::CirRaw{name} {{")
        # The library's header spells a field as C may.
        out.extend(f"            {var(f['name'], False)}: {self.rust_raw(f['type'], 'self.' + var(f['name'], True), 'keep')}," for f in fields)
        out.append("        })\n    }\n}\n")

    def rust_function(self, out: list[str], fn: dict) -> None:
        params, lets, taken, args = [], [], [], []
        first = fn["params"][0]
        handle = first["type"] in self.handles
        stem = snake(first["type"]) + "_"
        name = ident(fn["name"])
        method = ident(fn["called"] or name.removeprefix(stem))
        for p in fn["params"]:
            ty, key = p["type"], "self" if p is first else var(p["name"], True)
            pointer = lambda x: f"{x}.0.ptr()" if self.handles[ty]["given"] else f"{x}.0.as_ptr()"
            declared = ""
            if ty == "bytes":
                declared = "&[u8]"
                args += [f"input({key})", f"{key}.len() as i64"]
            elif p["list"]:
                each = "&" + ty if ty in self.handles else self.rust_type(ty, "")
                declared = f"&[{each}]"
                if ty == "Type":
                    args.append(f"input({key}).cast()")
                else:
                    value = pointer("x") if ty in self.handles else self.rust_raw(ty, "x")
                    lets.append(f"let mut {key}_raw = Vec::with_capacity({key}.len());\n        for x in {key} {{ {key}_raw.push({value}); }}")
                    args.append(f"{key}_raw.as_mut_ptr()")
                args.append(f"{key}.len() as i64")
            elif ty in self.handles:
                declared = ("" if p.get("takes") else "&") + ty
                if p.get("takes"):  # Last, for what may fail before it leaves the function to be dropped here.
                    taken.append(f"let {key} = ManuallyDrop::new({key});")
                args.append(pointer(key))
            elif ty in self.records:
                declared = "&" + self.rust_type(ty, "")
                lets.append(f"let mut {var(p['name'], True)}_raw = {self.rust_raw(ty, key)};")
                args.append(f"&mut {var(p['name'], True)}_raw")
            else:
                declared = self.rust_type(ty, "")
                lets.append(f"let {key}_raw = {self.rust_raw(ty, key)};")
                args.append(f"{key}_raw")
            if p is not first:
                params.append(f"{key}: {declared}")
        if fn["options"]:
            params.append(f"options: {self.rust_type(fn['options'], '')}")
            lets.append("let mut options_raw = options.raw(&mut keep)?;")
            args.append("&mut options_raw")
        keeps = handle and self.handles[first["type"]]["keeps"]
        life = f"<{chr(39)}_>" if not handle and self.borrows(first["type"]) else ""
        gives = fn["gives"]
        plain = self.plain(fn)
        owner = first["type"] + life
        if out[-1] == f"}} // {owner}\n":
            out[-1] = ""
        else:
            out.append(f"impl {owner} {{")
        out.extend(self.rust_doc(fn["doc"], "    "))
        head = f"    pub fn {method}({', '.join(['&mut self' if keeps else '&self', *params])})"
        lets = "".join(x + "\n        " for x in (["let mut keep = Keep::new();"] if any("keep" in x for x in lets) else []) + lets + taken)
        raw = "ffi::cir_raw_" + name
        if fn["new"]:
            if not handle and not any(p["type"] in self.handles for p in fn["params"]):
                args.insert(0, "INTERFACE_ID")
            out.append(f"""{head} -> Result<{gives}> {{
        {lets}let mut why = ptr::null_mut();
        // SAFETY: all that is lent lives through the call, which copies what it keeps.
        let made = unsafe {{ {raw}({', '.join([*args, '&mut why'])}) }};
        NonNull::new(made).map({gives}).ok_or_else(|| told(why))
    }}""")
        elif plain:
            ty = self.rust_type(gives) if gives else "()"
            out.append(f"""{head} -> Result<{ty}> {{
        {lets}// SAFETY: the builder checks every value, and copies the texts that it keeps.
        let given = unsafe {{ {raw}({', '.join(args)}) }};
        self.0.check()?;
        Ok(given)
    }}""")
        elif gives == "bytes":
            out.append(f"""{head} -> &[u8] {{
        let mut size = 0;
        // SAFETY: the bytes are never written, and are the handle's.
        unsafe {{
            let bytes = {raw}({', '.join([*args, '&mut size'])});
            slice::from_raw_parts(bytes, size as usize)
        }}
    }}""")
        elif gives in self.records:
            fields = []
            for f in self.records[gives]["fields"]:
                at = "raw." + var(f["name"], False)
                ty = f["type"]
                fields.append(f"{var(f['name'], True)}: " + (f"lent({at})" if ty == "text" else f"{at} as usize" if ty in ("size", "address") else at))
            out.append(f"""{head} -> {self.rust_type(gives, "'_")} {{
        // SAFETY: the record and its texts are the handle's, and are never written again.
        unsafe {{
            let raw = &*{raw}({', '.join(args)});
            {gives} {{ {', '.join(fields)} }}
        }}
    }}""")
        elif gives:
            ty, value = self.rust_type(gives), "found"
            if gives == "address":
                ty, value = "Option<usize>", "(found != 0).then_some(found as usize)"
            out.append(f"""{head} -> Result<{ty}> {{
        {lets}// SAFETY: all that is lent lives through the call.
        let found = unsafe {{ {raw}({', '.join(args)}) }};
        Ok({value})
    }}""")
        else:
            out.append(f"""{head} -> Result<()> {{
        {lets}// SAFETY: all that is lent lives through the call, which copies what it keeps.
        unsafe {{
            {raw}({', '.join(args)});
            kept(ffi::cir_raw_{snake(first['type'])}_error(self.0.as_ptr()))
        }}
    }}""")
        out.append(f"}} // {owner}\n")
        if gives == "bytes":
            out.append(f"impl Deref for {owner} {{\n    type Target = [u8];\n    fn deref(&self) -> &[u8] {{\n        self.{method}()\n    }}\n}}\n")
            out.append(f"impl AsRef<[u8]> for {owner} {{\n    fn as_ref(&self) -> &[u8] {{\n        self\n    }}\n}}\n")

    def rust(self) -> str:
        out = [f"const INTERFACE_ID: u64 = 0x{self.said['id']};\n"] if any(fn["new"] for fn in self.said["functions"]) else [""]
        for e in self.said["enums"]:
            self.rust_enum(out, e)
        for r in self.said["records"]:
            self.rust_record(out, r)
        for h in self.said["handles"]:
            if h["given"]:
                continue
            name, key = h["name"], snake(h["name"])
            out.extend([*self.rust_doc(h["doc"]), "#[derive(Debug)]", f"pub struct {name}(NonNull<ffi::Cir{name}>);\n"])
            out.append(f"impl Drop for {name} {{\n    fn drop(&mut self) {{\n        // SAFETY: nothing else has the handle.\n"
                       f"        unsafe {{ ffi::cir_raw_{key}_free(self.0.as_ptr()) }}\n    }}\n}}\n")
        for fn in self.said["functions"]:
            self.rust_function(out, fn)
        return "\n".join(re.sub(r"^\} // .*$", "}", x) for x in out)


def snake(name: str) -> str:
    return "".join(("_" if i and c.isupper() else "") + c.lower() for i, c in enumerate(name))
