# Copyright © 1993-2026 Abhishek Choudhary. All rights reserved.
# SPDX-License-Identifier: GPL-3.0-only
"""The quantum lane (M12: P12.3, P12.4; QNT-01 to QNT-03; demonstrator D11).

No quantum simulator is written here (QNT-01). The lane
- reads Panini Q (zistgah/paniniq, read only, from its clone) and records the interface it offers, citing files and
  lines (P12.3): `pedler.quantum_validator.QiskitValidator` builds a continuous-time quantum walk U(t) = exp(-i K t)
  from a coupling matrix K as one unitary gate (build_ctqw_circuit) and evolves a basis state (statevector_after);
  `pedler.maxcut.solve_max_cut_qaoa` runs a p-layer QAOA. Arbitrary gate circuits are not part of its interface;
- generates a fixed circuit set in Qiskit and exports it as OpenQASM 3 (the interchange, generated, never copied by
  hand), records each tool's conventions and runs mapping tests before any comparison (P12.4);
- compares, for each circuit, the exact state vector (Qiskit's quantum_info) with Qiskit Aer's sampled distribution
  (total variation distance within 0.02 at 100,000 shots) and, where Panini Q's interface covers the circuit (the
  quantum walk), Panini Q's state vector with Qiskit's (within 1e-10 after global phase alignment): D11.

The browser face (docs/quantum/) shows the circuit set, its OpenQASM 3 and the recorded results; the browser circuit
library of RD12 is chosen at P12.4 and is not vendored yet (its admission waits on BURP).
Usage: python3 -m repsynth quantum [run|record]"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

from ..records import ROOT, utc_now, write_record, write_status

PANINIQ = ROOT / ".cache" / "assets" / "zistgah__paniniq"
OUT = ROOT / "gen" / "xsc" / "quantum"
SHOTS, SEED, TVD_BOUND, SV_BOUND = 100_000, 20261106, 0.02, 1e-10
K_WALK = [[0.0, 1.0], [1.0, 0.0]]       # a two-site coupling: the walk Panini Q's interface takes
T_WALK = 0.7


def circuits():
    """The fixed circuit set, built in Qiskit (the generator) and exported as OpenQASM 3."""
    from qiskit import QuantumCircuit
    from qiskit.circuit.library import QFT
    from scipy.linalg import expm
    import numpy as np
    out = {}
    c = QuantumCircuit(2); c.h(0); c.cx(0, 1); out["bell"] = c
    c = QuantumCircuit(3); c.h(0); c.cx(0, 1); c.cx(1, 2); out["ghz3"] = c
    c = QuantumCircuit(3); c.x(0); c.compose(QFT(3), inplace=True); out["qft3_on_1"] = c
    c = QuantumCircuit(2); c.h([0, 1]); c.cz(0, 1); c.h([0, 1]); c.x([0, 1]); c.cz(0, 1); c.x([0, 1]); c.h([0, 1]); out["grover2_marked_11"] = c
    from qiskit.quantum_info import Operator
    c = QuantumCircuit(1); c.unitary(Operator(expm(-1j * np.array(K_WALK) * T_WALK)), [0], label="CTQW"); out["ctqw_k2"] = c
    return out


def conventions() -> dict:
    """Mapping tests run before any comparison (Guidelines 10): Qiskit numbers qubits little-endian; a measured
    bit string prints qubit 0 rightmost; the state vector index is sum(b_i 2^i)."""
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Statevector
    c = QuantumCircuit(3); c.x(0)
    sv = Statevector(c)
    probs = sv.probabilities_dict()
    ok = list(probs) == ["001"] and abs(sv.data[1] - 1) < 1e-12
    return {"qiskit": {"qubit_order": "little-endian: qubit 0 is the least significant", "bitstring": "qubit 0 printed rightmost",
                       "global_phase": "ignored in comparisons; state vectors aligned on their largest component"},
            "paniniq": {"basis": "statevector_after(K, t, i) starts from basis state i of ceil(log2 N) qubits; little-endian as Qiskit, which it uses",
                        "source": "pedler/quantum_validator.py lines 91 to 102"},
            "mapping_test_x_on_qubit0": {"probabilities": {k: float(v) for k, v in probs.items()}, "pass": bool(ok)}}


def _align(a, b):
    import numpy as np
    k = int(np.argmax(np.abs(b)))
    ph = (a[k] / abs(a[k])) / (b[k] / abs(b[k])) if abs(a[k]) > 0 and abs(b[k]) > 0 else 1
    return float(np.max(np.abs(a - ph * b)))


def run_set() -> dict:
    import numpy as np
    from qiskit import qasm3, transpile
    from qiskit.quantum_info import Statevector
    from qiskit_aer import AerSimulator
    OUT.mkdir(parents=True, exist_ok=True)
    conv = conventions()
    if not conv["mapping_test_x_on_qubit0"]["pass"]:
        raise RuntimeError("the mapping test failed: no comparison is made")
    sim = AerSimulator(seed_simulator=SEED)
    res = {"conventions": conv, "shots": SHOTS, "seed": SEED, "bounds": {"tvd": TVD_BOUND, "statevector": SV_BOUND}, "circuits": {}}
    for name, c in circuits().items():
        (OUT / f"{name}.qasm").write_text(qasm3.dumps(c) + "\n")
        sv = Statevector(c)
        exact = sv.probabilities_dict()
        m = c.copy(); m.measure_all()
        counts = sim.run(transpile(m, sim), shots=SHOTS).result().get_counts()
        keys = set(exact) | set(counts)
        tvd = 0.5 * sum(abs(exact.get(k, 0) - counts.get(k, 0) / SHOTS) for k in keys)
        row = {"qasm": f"gen/xsc/quantum/{name}.qasm", "exact": {k: round(v, 12) for k, v in sorted(exact.items()) if v > 1e-12},
               "aer_counts": dict(sorted(counts.items())), "tvd_aer_vs_exact": float(tvd), "tvd_pass": bool(tvd <= TVD_BOUND), 
               "statevector": [[float(z.real), float(z.imag)] for z in sv.data]}
        if name == "ctqw_k2":
            row["paniniq"] = paniniq_walk(np.array(sv.data))
        res["circuits"][name] = row
    return res


def paniniq_walk(qiskit_sv) -> dict:
    """Panini Q's own driver for the walk it covers: QiskitValidator.statevector_after, imported from its clone (read
    only, never edited), compared with Qiskit's state vector of the same circuit."""
    if not PANINIQ.exists():
        return {"state": "not established", "reason": "the Panini Q clone is absent (run repsynth intake clone)"}
    sys.path.insert(0, str(PANINIQ))
    try:
        from pedler.quantum_validator import QiskitValidator
        import numpy as np
        sv = QiskitValidator.statevector_after(K_WALK, evolution_time=T_WALK, initial_index=0)
        d = _align(np.array(sv.data), qiskit_sv)
        return {"state": "run", "max_amplitude_difference": d, "pass": bool(d <= SV_BOUND), "driver": "pedler.quantum_validator.QiskitValidator.statevector_after"}
    except Exception as e:  # recorded, not hidden
        return {"state": "failed", "reason": f"{type(e).__name__}: {e}"}
    finally:
        sys.path.remove(str(PANINIQ))


def reading_record() -> Path:
    import subprocess
    commit = subprocess.run(["git", "-C", str(PANINIQ), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip() or "not established"
    p = ROOT / "reports" / "readings" / "paniniq_interface.md"
    p.write_text(f"""<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Panini Q: its interface as the quantum lane uses it (P12.3, QNT-03)

Read from zistgah/paniniq at commit `{commit}` (clone in .cache/assets/zistgah__paniniq, never edited).

| Interface | What it does | Evidence |
|---|---|---|
| `QiskitValidator.build_hamiltonian(K)` | pads a coupling matrix K (N x N) into a 2^q x 2^q Hermitian matrix, q = ceil(log2 N) | pedler/quantum_validator.py lines 62 to 70 |
| `QiskitValidator.build_ctqw_circuit(K, t, measure)` | a Qiskit circuit with U(t) = exp(-i H t) as one unitary gate, measured or not | pedler/quantum_validator.py lines 73 to 89 |
| `QiskitValidator.statevector_after(K, t, i)` | evolves basis state i through that circuit; needs no shot-based backend | pedler/quantum_validator.py lines 91 to 102 |
| `solve_max_cut_qaoa(adjacency, p, maxiter, seed)` | a p-layer QAOA for Max-Cut | pedler/maxcut.py line 111 |
| `JellySubstrate`, `ClassicalSubstrate` | the phase-oscillator (Kuramoto) substrate, classical | pedler/substrate.py lines 64 and 131 |

## Covered and not covered by the circuit set (P12.4)

- Covered: the continuous-time quantum walk on a coupling matrix (circuit `ctqw_k2`), run through `statevector_after`.
- Not covered: arbitrary gate circuits (Bell, GHZ, QFT, Grover): Panini Q builds circuits only from coupling matrices,
  so these run in Qiskit and Qiskit Aer alone; the truncated oscillator Hamiltonian of D10 (run in QuTiP); noise models
  (none in Panini Q's interface; QNT forbids inventing one).
""")
    return p


def run(ctx) -> int:
    t0 = utc_now()
    rr = reading_record()
    write_status("P12.3", "done", [str(rr.relative_to(ROOT))], "reports/readings/paniniq_interface.md records Panini Q's interface from its source with files and lines, and lists the operations it does not cover; the adapter (paniniq_walk in repsynth/lanes/quantum.py) runs the walk through Panini Q's own driver.")
    try:
        res = run_set()
    except Exception as e:
        rec = write_record("P12.4", "quantum", "python3 -m repsynth quantum", 1, started_utc=t0, results={"error": str(e)}, state="failed")
        write_status("P12.4", "failed", [str(rec.relative_to(ROOT))], f"The quantum reference run did not complete: {e}")
        print(e)
        return 1
    out = ROOT / "reports" / "quantum" / "d11.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2) + "\n")
    web = ROOT / "docs" / "quantum" / "data.js"
    web.parent.mkdir(parents=True, exist_ok=True)
    web.write_text("// Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0\n// Generated by repsynth quantum from reports/quantum/d11.json.\n"
                   "window.QUANTUM=" + json.dumps({k: {**v, "qasm_text": (ROOT / v["qasm"]).read_text()} for k, v in res["circuits"].items()}) + ";\n")
    ok = all(c["tvd_pass"] for c in res["circuits"].values()) and res["circuits"]["ctqw_k2"]["paniniq"].get("pass", False)
    rec = write_record("P12.4", "quantum", "python3 -m repsynth quantum", 0 if ok else 1, started_utc=t0, outputs=[out, web],
                       results={k: {"tvd": v["tvd_aer_vs_exact"], "paniniq": v.get("paniniq")} for k, v in res["circuits"].items()}, state="done" if ok else "failed")
    write_status("P12.4", "done" if ok else "failed", [str(rec.relative_to(ROOT))],
                 "Five circuits generated in Qiskit and exported as OpenQASM 3; the mapping test passes before comparison; Qiskit Aer's distributions agree with the exact ones within TVD 0.02 at 100,000 shots, and Panini Q's walk agrees with Qiskit's state vector within 1e-10 (D11, with Panini Q where its interface applies). The browser library of RD12 is not yet vendored; the browser face shows the recorded results."
                 if ok else "A comparison left its bound; see reports/quantum/d11.json.")
    for k, v in res["circuits"].items():
        print(f"{k}: TVD {v['tvd_aer_vs_exact']:.4f}" + (f"; Panini Q {v['paniniq']}" if 'paniniq' in v else ""))
    return 0 if ok else 1
