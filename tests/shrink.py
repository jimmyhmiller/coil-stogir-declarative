#!/usr/bin/env python3
"""The smallest program it can find that fails as a seed of cir-fuzz does.

  tests/shrink.py FUZZER SEED [KIND]

FUZZER is cir-fuzz built. A smaller program must fail the same way: KIND is
text its output must have (by default, which compile gave something else, or
`panic:`, or for one that does neither not being done in three seconds). Prints the CIR_FUZZ_CUT to
give FUZZER, which then shows that program (`FUZZER 1 SEED`).
"""
import os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

fuzzer, seed = sys.argv[1:3]

def run(cuts):
    try:
        done = subprocess.run([fuzzer, "1", seed], env={**os.environ, "CIR_FUZZ_CUT": "".join(cuts)},
                              capture_output=True, text=True, errors="replace", timeout=3)
        return done.stdout + done.stderr
    except subprocess.TimeoutExpired as stopped:
        return (stopped.stdout or b"").decode(errors="replace") + "no end"

first = run("")
kind = sys.argv[3] if len(sys.argv) > 3 else next(
    (k for k in ("quick round", "optimized round", "panic:", "no end") if k in first), None)
if not kind or kind not in first:
    sys.exit("that seed does not fail so")

# A program that needs longer than the interpreter is given says nothing.
def fails(cuts):
    said = run(cuts)
    return kind in said and (kind != "optimized round" or "quick round" not in said) and "the interpreter did not finish" not in said

cuts = ["."] * len(re.findall(r"^  (?:%v\d+ = |(?:BR|CONDBR|SWITCH) )", first.split("; f as CIR")[-1] if "; f as CIR" in first else first, re.M))
if kind == "no end":
    cuts += ["."] * (2 * len(cuts))  # not all of it had been printed
size = max(1, len(cuts) // 4)
with ThreadPoolExecutor(8) as crew:
    while True:
        before = list(cuts)
        for to in "01":
            at = 0
            while at < len(cuts):
                tries = []
                for k in range(8):
                    span = range(at + k * size, min(len(cuts), at + (k + 1) * size))
                    if any(cuts[i] == "." for i in span):
                        tries.append([to if i in span and c == "." else c for i, c in enumerate(cuts)])
                for attempt, bad in zip(tries, crew.map(fails, tries)):
                    if bad:
                        merged = [a if a != "." else c for a, c in zip(attempt, cuts)]
                        if merged == attempt or fails(merged):
                            cuts = merged
                at += 8 * size
        print(f"parts of {size}: {cuts.count('.')} of {len(cuts)} instructions left", file=sys.stderr)
        if size == 1 and cuts == before:
            break
        size = max(1, size // 2)
print("".join(cuts))
