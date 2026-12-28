#!/usr/bin/env python3
"""Check coverage, weighting, and the comparison boundaries of the paired report."""
import csv
import hashlib
import json
import shutil
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vector_map as report


def table(path, rows):
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class Paired(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for folder, arch in report.MACHINES:
            d = self.root / folder
            d.mkdir()
            src = b"int f(void) { return 3; }"
            (d / "kernels.c").write_bytes(src)
            target = "-mcpu=native" if arch == "arm64" else "-march=native"
            info = dict(target=target, commands={arm: [arm, target] for arm in report.ARMS},
                        compiler_sha256={arm: arm for arm in report.ARMS}, os="test", clang="test", stogir="test",
                        backend="b", frontend="f", arch=arch, cpu="A < B & C", optimization=3,
                        source_sha256=hashlib.sha256(src).hexdigest(), sizes=[1, 31], scenarios=True,
                        rounds=3, us=50, compile_rounds=3, threads=1)
            (d / "manifest.json").write_text(json.dumps(info))
            (d / "index.html").write_text("<title>Test measurements</title>")
            coverage, times, builds = [], [], []
            for k, family, lengths in [("test", "integer", [1, 31]), ("constant", "fixed", [4])]:
                for arm in report.ARMS:
                    width = 128 if arm == "Stogir" else 0
                    coverage.append(dict(kernel=k, family=family, compiler=arm, text_bytes=48,
                                         kind="packed" if width else "scalar", widest_packed_bits=width))
                for n in lengths:
                    for scenario in ("standard", "offset"):
                        factor = 1 if scenario == "standard" else (4 if n == 31 else 0.5)
                        values = {f"{arm}_{m}": n * (factor if arm == "Stogir" else 1)
                                  for m in report.METRICS for arm in report.ARMS}
                        times.append(dict(kernel=k, family=family, n=n, fixed=family == "fixed",
                                          scenario=scenario, **values))
            for arm in report.ARMS:
                for i, ns in enumerate((120, 10000, 100)):
                    builds.append(dict(compiler=arm, round=i, **dict.fromkeys(report.COSTS, ns)))
            table(d / "coverage.csv", coverage)
            table(d / "performance.csv", times)
            table(d / "compile.csv", builds)
            with zipfile.ZipFile(d / "vectorization.zip", "w") as z:
                z.writestr("tests/input.c", src)
                for name in ("index.html", "performance.csv", "kernels.c", "manifest.json"):
                    z.write(d / name, name)
        self.x86 = self.root / "x86"

    def test_avx2_target(self):
        extra = self.root / "avx2"
        shutil.copytree(self.x86, extra)
        with self.assertRaisesRegex(ValueError, "must use -march=x86-64-v3"):
            report.combine(self.root)
        path = extra / "manifest.json"
        config = json.loads(path.read_text())
        config["target"] = "-march=x86-64-v3"
        config["commands"]["Stogir"][1] = config["target"]
        path.write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "must use -march=x86-64-v3"):
            report.combine(self.root)
        config["commands"]["LLVM"][1] = config["target"]
        path.write_text(json.dumps(config))
        report.render(self.root)
        self.assertEqual([d["folder"] for d in report.combine(self.root)], ["apple", "x86", "avx2"])
        for name in ("runtime.svg", "coverage.svg"):
            doc = ElementTree.parse(self.root / name)
            self.assertIn("x86-64-v3", "".join(doc.getroot().itertext()))
        with zipfile.ZipFile(self.root / "stogir-llvm.zip") as archive:
            self.assertIn("avx2/index.html", archive.namelist())
            self.assertIn("avx2/performance.csv", archive.namelist())
        for key, value in [("cpu", "Different CPU"), ("compiler_sha256", {"LLVM": "different"}),
                           ("commands", {"Stogir": ["c", "-march=x86-64-v3"]}),
                           ("commands", {a: [a, config["target"], "-mavx512f"] for a in report.ARMS}),
                           ("commands", {}), ("compiler_sha256", {})]:
            path.write_text(json.dumps({**config, key: value}))
            with self.assertRaises(ValueError):
                report.combine(self.root)

    def test_x86_pair(self):
        (self.root / "apple").rename(self.root / "unmeasured")
        with self.assertRaisesRegex(ValueError, "pair the native x86"):
            report.combine(self.root)
        extra = self.root / "avx2"
        shutil.copytree(self.x86, extra)
        path = extra / "manifest.json"
        config = json.loads(path.read_text())
        config["target"] = "-march=x86-64-v3"
        for command in config["commands"].values():
            command[1] = config["target"]
        path.write_text(json.dumps(config))
        report.render(self.root)
        self.assertEqual([d["folder"] for d in report.combine(self.root)], ["x86", "avx2"])
        for name in ("runtime.svg", "coverage.svg"):
            text = "".join(ElementTree.parse(self.root / name).getroot().itertext())
            self.assertIn("x86-64 native", text)
            self.assertIn("x86-64-v3", text)
            self.assertNotIn("Arm64", text)
        with zipfile.ZipFile(self.root / "stogir-llvm.zip") as archive:
            paths = archive.namelist()
            self.assertEqual(paths.count("tests/input.c"), 1)
            self.assertIn("x86/performance.csv", paths)
            self.assertIn("avx2/performance.csv", paths)
            self.assertFalse(any(p.startswith("apple/") for p in paths))
        for key in ("cpu", "compiler_sha256", "backend", "frontend", "rounds"):
            path.write_text(json.dumps({**config, key: "different"}))
            with self.assertRaises(ValueError):
                report.combine(self.root)

    def test_views(self):
        a, b = report.combine(self.root)
        for machine in [a, b]:
            self.assertEqual(sum(len(k[4]) for k in machine["kernels"]), 3)
            self.assertEqual(machine["builds"]["Kernels"][:2], [120, 120])
            self.assertEqual(machine["scenarios"]["offset"][0], 3)
            self.assertAlmostEqual(machine["scenarios"]["offset"][1], 1)
        page = report.render(self.root).read_text()
        self.assertNotIn("__PAIRED_RESULTS__", page)
        self.assertNotIn("A < B & C", page)
        root = ElementTree.parse(self.root / "coverage.svg")
        self.assertIn("Stogir 2", "".join(root.getroot().itertext()))
        chart = ElementTree.parse(self.root / "runtime.svg")
        self.assertIn("0% cycles", "".join(chart.getroot().itertext()))
        with zipfile.ZipFile(self.root / "stogir-llvm.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertNotIn('<a href="stogir-llvm.zip"', archive.read("index.html").decode())
            for file in ("runtime.svg", "coverage.svg", "apple/index.html", "x86/index.html",
                         "apple/performance.csv", "x86/performance.csv"):
                self.assertEqual(archive.read(file), (self.root / file).read_bytes())

    def test_archived_path(self):
        with zipfile.ZipFile(self.x86 / "vectorization.zip", "a") as z:
            z.writestr("../misplaced", "data")
        with self.assertRaisesRegex(ValueError, "invalid archive path"):
            report.render(self.root)

    def test_fixed_scenario_length(self):
        rows = list(report.read(self.x86, "performance.csv"))
        rows[-1]["n"] = 5
        table(self.x86 / "performance.csv", rows)
        with self.assertRaisesRegex(ValueError, "changed length"):
            report.combine(self.root)

    def test_snapshot(self):
        path = self.x86 / "manifest.json"
        info = json.loads(path.read_text())
        for key, val in [("backend", "other"), ("frontend", None), ("dirty", True),
                         ("arch", "arm64"), ("optimization", 2), ("rounds", 1), ("source_sha256", "wrong")]:
            with self.subTest(key=key):
                path.write_text(json.dumps({**info, key: val}))
                with self.assertRaises(ValueError):
                    report.combine(self.root)

    def test_incomplete_grid(self):
        for name in ["coverage.csv", "performance.csv", "compile.csv"]:
            rows = list(report.read(self.x86, name))
            for change in [rows[1:], rows + [rows[0]]]:
                with self.subTest(file=name, count=len(change)):
                    table(self.x86 / name, change)
                    with self.assertRaises(ValueError):
                        report.combine(self.root)
            table(self.x86 / name, rows)

    def test_matching_scenarios(self):
        rows = list(report.read(self.x86, "performance.csv"))
        rows[1]["scenario"] = "different"
        table(self.x86 / "performance.csv", rows)
        with self.assertRaisesRegex(ValueError, "scenarios"):
            report.combine(self.root)

    def test_invalid_measurement(self):
        rows = list(report.read(self.x86, "performance.csv"))
        for value in ["NaN", "inf", "-1", "0"]:
            rows[0]["LLVM_ns"] = value
            table(self.x86 / "performance.csv", rows)
            with self.assertRaisesRegex(ValueError, "positive"):
                report.combine(self.root)


if __name__ == "__main__":
    unittest.main()
