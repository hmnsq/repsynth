<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Panini Q: its interface as the quantum lane uses it (P12.3, QNT-03)

Read from zistgah/paniniq at commit `ba7292c90ac73f9f69ddda7cfa3276e44895c956` (clone in .cache/assets/zistgah__paniniq, never edited).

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
