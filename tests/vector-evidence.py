"""Test the measurement and disassembly rules without requiring a target CPU."""
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vector_tsvc
from vectorize import cases, evidence, groups, reachable, scenarios, stress_cases, x86_evidence


class TsvcObservations(unittest.TestCase):
    @patch("vector_tsvc.subprocess.run")
    def test_check_and_time_use_distinct_measurements(self, run):
        with TemporaryDirectory() as d:
            path = Path(d)
            (path / "state.bin").write_bytes(b"123")
            run.return_value.stderr = b"s331 256 3\n"
            rows, _, state = vector_tsvc.invoke(path, "check", 256, True)
            self.assertEqual(rows, {"s331": {"calls": 256, "size": 3}})
            self.assertEqual(state, b"123")
            run.return_value.stderr = b"s331 12 30 40\n"
            rows, _, state = vector_tsvc.invoke(path, "time", 256, False)
            self.assertEqual(rows, {"s331": {"ns": 12, "cycles": 30, "instructions": 40}})
            self.assertEqual(state, b"")
            for check, payload in [(True, b"0 3"), (True, b"1 2"), (True, b"1 3\ns331 1 3"),
                                   (False, b"0 30 40"), (False, b"1 0 40"), (False, b"1 30 0")]:
                run.return_value.stderr = b"s331 " + payload + b"\n"
                with self.assertRaises(ValueError):
                    vector_tsvc.invoke(path, "test", 256, check)


class Evidence(unittest.TestCase):
    def test_reachable(self):
        for arm, branch, ret in [(False, "jne 0x50", "retq"), (True, "tbz w3, #0x0, 0x50", "ret")]:
            body = [(branch, "10"), (ret, "20"), ("call 0x0", "30"),
                    ("<unknown>", "40"), ("nop", "50"), (ret, "60")]
            self.assertEqual(reachable(body, arm), (body[:2] + body[4:], True))
        body = [("jmp 0x0", "0"), ("ud2", "2")]
        self.assertEqual(reachable(body, False), (body[:1], True))

    def test_indirect(self):
        for arm, op in [(False, "jmpq *%r8 # 0x20"), (True, "br x8 ; 0x20")]:
            body = [(op, "10"), ("nop", "20")]
            self.assertEqual(reachable(body, arm), (body, False))

    def test_arm(self):
        for body in [["cnt.8b v0, v0", "addv.8b b0, v0"], ["ldr q1, [sp, #0x10]"]]:
            self.assertEqual(evidence(body)["kind"], "scalar")
        self.assertEqual(evidence(["str q1, [x0]"])["kind"], "memory")
        r = evidence(["ld3.8h { v0, v1, v2 }, [x1]", "mov.s v2[2], v3[0]", "st1.b { v2 }[1], [x4]"])
        self.assertEqual((r["kind"], r["structures"], r["lane_transfers"]), ("structure", 1, 2))
        r = evidence(["ushr.8b v1, v2, #2", "add.4s v0, v1, v2"])
        self.assertEqual((r["packed_64"], r["packed_128"], r["widest_packed_bits"]), (1, 1, 128))

    def test_x86(self):
        scalar = ["vcvtsi2sdq %r8, %xmm1, %xmm0", "vaddsd %xmm1, %xmm2, %xmm3",
                  "vpxor %xmm1, %xmm1, %xmm0", "vxorps %xmm2, %xmm2, %xmm2",
                  "vfmadd132ss %xmm1, %xmm2, %xmm0", "vpbroadcastd %xmm1, %zmm1"]
        self.assertEqual(x86_evidence(scalar)["kind"], "scalar")
        r = x86_evidence(["vmovdqu64 (%rdx), %zmm2", "vmovdqu %ymm2, (%rsp)"])
        self.assertEqual((r["kind"], r["vector_memory"], r["vector_stack"]), ("memory", 1, 1))
        self.assertEqual(x86_evidence(["pextrb $1, %xmm4, %eax"])["kind"], "structure")
        r = x86_evidence(["vgf2p8affineqb $8, %xmm1, %xmm2, %xmm0",
                          "vcvttpd2dq %ymm3, %xmm1", "vpshrdvw (%r8), %zmm5, %zmm5"])
        self.assertEqual((r["packed_128"], r["packed_256"], r["packed_512"]), (1, 1, 1))
        self.assertEqual(r["vector_memory"], 1)

    def test_inputs(self):
        names = set()
        for case in [*cases(), *stress_cases()]:
            self.assertNotIn(case.name, names)
            names.add(case.name)
            paths = [p.name for p in scenarios(case, False)]
            self.assertEqual(paths, ["standard"])
        for case in cases():
            paths = [p.name for p in scenarios(case, True)]
            self.assertEqual(len(set(paths)), len(paths))

    def test_geomean(self):
        rows = [dict(family="test", fixed=fixed, n=n, scenario=scenario,
                     cycles_ratio=r, instructions_ratio=r, ns_ratio=r)
                for fixed, n, r, scenario in [(False, 17, 2, "standard"), (False, 33, .5, "standard"),
                                              (True, 17, 1, "standard"), (False, 17, 3, "offset")]]
        group = {(r["scenario"], r["family"], r["size"]): r for r in groups(rows)}
        self.assertEqual(group["standard", "all", "all"]["cases"], 3)
        self.assertEqual(group["standard", "all", "all"]["cycles_ratio"], 1)
        self.assertEqual(group["standard", "test", "17"]["over_110"], 1)
        self.assertEqual(group["standard", "test", "fixed"]["cycles_ratio"], 1)


if __name__ == "__main__":
    unittest.main()
