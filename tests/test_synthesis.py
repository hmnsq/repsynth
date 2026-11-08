# © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
# SPDX-License-Identifier: GPL-3.0-or-later
"""WP-G1 acceptance: the chooser ranks substrates for the harmonic oscillator (from the recorded capability matrix)
and for non-ODE algorithms: a unitary map goes to the optical mesh as Supported, a general real map to the optical
SVD route with restrictions, and an integer kernel too large for 3^32 is refused for the ternary machine."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lanes"))
import synthesis  # noqa: E402


class Synth(unittest.TestCase):
    def test_ode(self):
        r = synthesis.choose({"kind": "ode", "model": "harmonic-oscillator"})
        self.assertEqual(r[0]["class"], "Supported")
        self.assertEqual(len(r), 4)

    def test_linear_maps(self):
        h = [[2 ** -0.5, 2 ** -0.5], [2 ** -0.5, -2 ** -0.5]]
        r = {x["substrate"]: x["class"] for x in synthesis.choose({"kind": "linear_map", "matrix": h})}
        self.assertEqual(r["optical (Clements mesh)"], "Supported")
        r = {x["substrate"]: x["class"] for x in synthesis.choose({"kind": "linear_map", "matrix": [[2, 1], [0, 3]]})}
        self.assertEqual(r["optical (SVD: two meshes and attenuators)"], "Supported with restrictions")
        self.assertEqual(r["digital binary (RV64)"], "Supported")

    def test_integer_kernel(self):
        r = {x["substrate"]: x["class"] for x in synthesis.choose({"kind": "integer_kernel", "op": "dot", "max_abs": 10 ** 5, "n": 10 ** 6})}
        self.assertEqual(r["digital ternary (xayebt, btblas)"], "Not realisable under stated constraints")
        self.assertEqual(r["digital binary (RV64)"], "Supported")


if __name__ == "__main__":
    unittest.main(verbosity=2)
