"""Draw the paired runtime and SIMD coverage charts from the same input as the interactive report."""
from collections import Counter, defaultdict
from statistics import geometric_mean
from html import escape
from pathlib import Path

FAMILIES = [
    ("Arithmetic", ["integer", "floating point", "division", "shift", "bits", "saturation", "overflow"]),
    ("Conversions", ["conversion", "widening", "narrowing"]),
    ("Memory layout", ["memory", "alias", "interleaved", "strided", "indirect"]),
    ("Control flow", ["condition", "control", "loop form", "nested", "ordered"]),
    ("Reductions & scans", ["reduction", "mask reduction", "prefix", "recurrence"]),
    ("Applied kernels", ["numeric", "image", "audio", "text", "bitmap"]),
]
LABELS = {
    "alias": "Aliasing", "bits": "Bit operations", "control": "Masks & search",
    "condition": "Conditions", "shift": "Shifts", "loop form": "Loop forms",
    "mask reduction": "Mask reductions", "prefix": "Prefix scans", "reduction": "Reductions",
    "ordered": "Ordered sums", "recurrence": "Recurrences", "numeric": "Numerical",
    "fixed": "Fixed loops", "SLP": "Straight-line SLP",
}


ink, muted, rule = "#142f3c", "#486473", "#d7e2e6"
fills = ["#51778d", "#038464", "#cf562e", "#dee6e8"]
colors = [ink, "#006f54", "#a93414", muted]


def sections(devices):
    keys = [(k[0], k[1]) for k in devices[0]["kernels"]]
    present = {f for _, f in keys}
    known = {name for _, group in FAMILIES for name in group}
    groups = FAMILIES + [("Fixed size", ["fixed", "SLP"]), ("Other", sorted(present - known - {"fixed", "SLP"}))]
    groups = [(g, [f for f in fs if f in present]) for g, fs in groups if present.intersection(fs)]
    return keys, present, groups


def target_label(device):
    if device["info"]["arch"] == "arm64":
        return "Arm64"
    return "x86-64-v3 · AVX2" if device.get("folder") == "avx2" else "x86-64 native"


def canvas(width, height, title, description):
    tags = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-labelledby="t d">',
        f'<title id="t">{escape(title)}</title>',
        f'<desc id="d">{escape(description)}</desc>',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}</style>',
    ]

    def rect(x, y, w, h, fill, radius=0):
        tags.append(f'<rect x="{x:g}" y="{y}" width="{w:g}" height="{h}" fill="{fill}" rx="{radius}"/>')

    def text(x, y, value, size=14, color=ink, weight=400, end=False):
        anchor = "middle" if end == "middle" else "end" if end else "start"
        tags.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}">{escape(str(value))}</text>')

    rect(0, 0, width, height, "#ffffff")
    return tags, rect, text


def coverage_svg(devices, destination):
    """Each row partitions one family into four disjoint sets, in a common order."""
    keys, present, groups = sections(devices)
    height = 349 + len(groups) * 35 + len(present) * 28
    page = 266 + 467 * len(devices)
    tags, rect, text = canvas(page, height, "Packed SIMD operations in Stogir and LLVM",
                              "Rows count functions with packed operations in both compilers, Stogir alone, LLVM alone or neither.")
    text(32, 37, "STOGIR   /   LLVM      ·      SCALAR C      ·      SIMD COVERAGE", 13, muted, 700)
    text(32, 87, "Where each compiler emits packed operations", 35, weight=700)
    text(32, 118, f"{len(keys):,} functions in {len(present)} families  ·  -O{devices[0]['info']['optimization']}  ·  Each bar spans one family. Numbers count functions.", 16, muted)
    text(32, 248, "Family", 14, muted, 600)
    text(219, 248, "Total", 14, muted, 600, True)
    counts = []
    for h, dev in enumerate(devices):
        if [(k[0], k[1]) for k in dev["kernels"]] != keys:
            raise ValueError("SIMD coverage requires identical kernels")
        values = Counter((k[1], int(not k[3][0][1]) * 2 + int(not k[3][1][1])) for k in dev["kernels"])
        counts.append(values)
        totals = [sum(values[f, j] for f in present) for j in range(4)]
        x = 248 + 467 * h
        rect(x - 12, 140, 452, 78, "#f0f5f6", 9)
        text(x + 4, 165, dev["info"]["cpu"].split(" w/ ")[0] + "  ·  " + target_label(dev), 15, muted, 600)
        a, b = totals[0] + totals[1], totals[0] + totals[2]
        text(x + 4, 198, f"Stogir {a:,}  ·  LLVM {b:,}", 23, weight=650)
        text(x + 423, 197, f"{a-b:+,} net", 17, colors[1 if a >= b else 2], 600, True)
        for j, (label, dx) in enumerate(zip(["Both", "Stogir only", "LLVM only", "Neither"], [190, 270, 351, 428])):
            text(x + dx, 248, label, 13, colors[j], 600, True)
        text(x, 248, "Overlap", 13, muted, 600)
    rect(32, 258, page - 64, 1, rule)
    y = 259
    for section, names in groups:
        text(32, y + 23, section.upper(), 12, muted, 700)
        y += 35
        for f in names:
            total = sum(counts[0][f, j] for j in range(4))
            text(32, y + 18, LABELS.get(f, f.capitalize()), 15, weight=500)
            text(219, y + 18, total, 14, muted, end=True)
            for h, c in enumerate(counts):
                x = 248 + 467 * h
                start = x
                for j, dx in enumerate([190, 270, 351, 428]):
                    n = c[f, j]
                    width = 132 * n / total
                    if n:
                        rect(start, y + 7, width, 12, fills[j])
                        start += width
                    text(x + dx, y + 18, n if n else "–", 15, colors[j] if n else "#75858b", 650 if j in (1, 2) and n else 400, True)
            rect(32, y + 26, page - 64, 1, "#edf2f3")
            y += 28
    text(32, y + 34, "Packed arithmetic or lane permutations on any reachable path count once. A wide memory transfer alone does not qualify.", 15, ink, 500)
    text(32, y + 60, "Coverage describes the code each compiler emits. Actual cycle counts depend on the path taken, array length and input values.", 14, muted)
    tags.append("</svg>")
    Path(destination).write_text("\n".join(tags) + "\n")


def shade(ratio):
    # Same neutral zone, saturation, and foreground contrast as the interactive grid.
    delta = abs(ratio - 1)
    strength = 0 if delta <= .03 else min(1, (delta / .4) ** .78)
    rgb = [round(v + (target - v) * strength) for v, target in
           zip((240, 243, 243), (5, 103, 81) if ratio < 1 else (175, 57, 28))]
    energy = [x/255/12.92 if x/255 <= .04045 else ((x/255+.055)/1.055)**2.4 for x in rgb]
    light = sum(x * w for x, w in zip(energy, (.2126, .7152, .0722)))
    return "#%02x%02x%02x" % tuple(rgb), "#fff" if light < .18 else "#030907" if light < .27 else ink


def delta(r, decimals=0):
    pct = round((r - 1) * 100, decimals)
    return (f"{pct:+.{decimals}f}%" if pct else "0%").replace("-", "−")


def runtime_svg(devices, destination):
    keys, present, groups = sections(devices)
    height = 438 + len(groups) * 35 + len(present) * 30
    page = 266 + 467 * len(devices)
    tags, rect, text = canvas(page, height, "Stogir vs LLVM by loop family and length",
                              "Percentage change in cycles per call. Negative values favor Stogir. "
                              "Each bar partitions the cases into Stogir leads, near ties and LLVM leads.")
    sizes = devices[0]["info"]["sizes"]
    cuts = [0, 16, 64, 1024]
    lengths = [[n for n in sizes if lo <= n < hi] for lo, hi in zip(cuts, cuts[1:] + [float("inf")])]
    spans = [ns for ns in lengths if ns]
    def short(n):
        return str(n) if n < 1000 else f"{n // 1000}k"

    cols = ["Mean"] + [str(min(ns)) if len(ns) == 1 else f"{short(min(ns))}–{short(max(ns))}" for ns in spans]
    table = []
    for d in devices:
        rows = defaultdict(list)
        for _, family, fixed, _, values in d["kernels"]:
            for i, pair in enumerate(values):
                n = None if fixed else sizes[i]
                row = n, pair[0] / pair[1]
                rows[family].append(row)
                rows["all"].append(row)
                if not fixed:
                    rows["variable"].append(row)
        table.append(rows)

    def price(x, y, w, ratio, mean=False):
        bg, fg = shade(ratio)
        rect(x, y, w, 26, bg, 3)
        text(x + w/2, y + 18, delta(ratio, 1 if mean else 0), 14, fg, 700 if mean else 500, "middle")

    def line(y, key, label, count):
        text(32, y + 18, label, 15, ink, 650 if key == "variable" else 500)
        text(219, y + 18, f"{count:,}", 14, muted, end=True)
        for h, rows in enumerate(table):
            x = 241 + 467 * h
            all_ratios = [r for n, r in rows[key]]
            price(x, y, 70, geometric_mean(all_ratios), True)
            span = 246 / len(spans)
            for i, group in enumerate(spans):
                values = [r for n, r in rows[key] if n in group]
                if values:
                    price(x + 73 + i*span, y, span - 3, geometric_mean(values))
            if not any(n for n, _ in rows[key]):
                text(x + 84, y + 18, "One size per function", 13, muted)
            start = x + 332
            wins = sum(r < .90 for r in all_ratios)
            losses = sum(r > 1.10 for r in all_ratios)
            for amount, color in zip([wins, len(all_ratios) - wins - losses, losses], [fills[1], fills[3], fills[2]]):
                if amount:
                    w = 118 * amount / len(all_ratios)
                    rect(start, y + 7, w, 12, color)
                    start += w

    text(32, 36, "STOGIR   /   LLVM      ·      SCALAR C      ·      CPU CYCLES", 13, muted, 700)
    text(32, 84, "How loop shape and length affect speed", 35, weight=700)
    text(32, 116, f"{len(keys):,} functions in {len(present)} families  ·  {len(table[0]['all']):,} standard cases per target  ·  -O{devices[0]['info']['optimization']}", 16, muted)
    text(32, 168, "Cycles per call", 18, ink, 650)
    text(32, 194, "Stogir relative to LLVM", 15, muted)
    for h, d in enumerate(devices):
        x = 241 + 467*h
        cpu = d["info"]["cpu"].split(" w/ ")[0]
        build = d["builds"]["Kernels"]
        overall = geometric_mean(r for n, r in table[h]["all"])
        rect(x - 4, 139, 459, 78, "#f0f5f6", 9)
        text(x + 12, 164, cpu + "  ·  " + target_label(d), 15, muted, 600)
        color = colors[1] if overall < .97 else colors[2] if overall > 1.03 else ink
        text(x + 12, 198, delta(overall, 1) + " cycles", 24, color, 650)
        text(x + 438, 197, f"{build[1]/build[0]:.2f}× compile speed", 17, ink, 600, True)
        text(x + 35, 298, cols[0], 13, muted, 650, "middle")
        for i, label in enumerate(cols[1:]):
            text(x + 73 + (i+.5)*246/len(spans) - 1.5, 298, label, 11 if len(label) > 7 else 13, muted, 600, "middle")
        text(x + 391, 298, "Share of cases", 13, muted, 600, "middle")
    text(32, 259, "Fewer cycles", 14, colors[1], 600)
    for i, r in enumerate((.60, .80, .90, 1, 1.1, 1.2, 1.4)):
        price(137 + 54*i, 240, 51, r)
    text(526, 259, "More cycles", 14, colors[2], 600)
    for x, label, color in zip([695, 862, 1025], ["Stogir leads", "Within ±10%", "LLVM leads"], [fills[1], fills[3], fills[2]]):
        rect(x, 248, 20, 11, color, 1)
        text(x + 28, 259, label, 14, ink, 500)
    text(32, 298, "Family", 14, muted, 600)
    text(219, 298, "Kernels", 13, muted, 600, True)
    rect(32, 308, page - 64, 1, rule)
    y = 316
    dynamic = sum(not k[2] for k in devices[0]["kernels"])
    if dynamic:
        line(y, "variable", "All variable lengths", dynamic)
        y += 30
    for section, names in groups:
        text(32, y + 23, section.upper(), 12, muted, 700)
        y += 35
        for f in names:
            line(y, f, LABELS.get(f, f.capitalize()), sum(f == family for k, family in keys))
            y += 30
    text(32, y + 29, "Each cell is a geometric mean of cycle ratios for the lengths shown. Negative values favor Stogir. Gray cells are within 3%.", 14, ink, 500)
    text(32, y + 53, "The headline counts fixed functions once. Compile speed compares median elapsed time for the full kernel file, excluding linking.", 14, muted)
    tags.append("</svg>")
    Path(destination).write_text("\n".join(tags) + "\n")
