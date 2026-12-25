<!-- Copyright © 1993-2026 Abhishek Choudhary. All rights reserved. SPDX-License-Identifier: CC-BY-SA-4.0 -->
# Capability matrix (P12.2)

Models by substrates; every class comes from the run record named beside it (MRD 9.12, XSC-04).

| Model | Substrate | Class | Largest error over the amplitude | Evidence |
|---|---|---|---:|---|
| exponential-decay | mechanical | Supported | 1.92e-12 | records/20261106T184603Z_P12.1_compile-exponential-decay-mechanical.json |
| exponential-decay | analogue | Supported with restrictions | 1.92e-12 | records/20261106T184603Z_P12.1_compile-exponential-decay-analogue.json |
| exponential-decay | digital | Supported with restrictions | 3.04e-08 | records/20261106T184603Z_P12.1_compile-exponential-decay-digital.json |
| exponential-decay | quantum | Not realisable under stated constraints |  | only a harmonic oscillator (x' = a v, v' = -b x with a b > 0) maps to a truncated oscillator Hamiltonian |
| harmonic-oscillator | mechanical | Supported | 5.02e-08 | records/20261106T184603Z_P12.1_compile-harmonic-oscillator-mechanical.json |
| harmonic-oscillator | analogue | Supported with restrictions | 5.02e-08 | records/20261106T184603Z_P12.1_compile-harmonic-oscillator-analogue.json |
| harmonic-oscillator | digital | Supported with restrictions | 4.40e-06 | records/20261106T184603Z_P12.1_compile-harmonic-oscillator-digital.json |
| harmonic-oscillator | quantum | Approximate | 4.27e-07 | records/20261106T184605Z_P12.1_compile-harmonic-oscillator-quantum.json |
| damped-driven-oscillator | mechanical | Not realisable under stated constraints |  | der(v) = -2*zeta*omega*v - omega^2*x + F*cos(omega_d*t): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| damped-driven-oscillator | analogue | Not realisable under stated constraints |  | der(v) = -2*zeta*omega*v - omega^2*x + F*cos(omega_d*t): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| damped-driven-oscillator | digital | Not realisable under stated constraints |  | der(v) = -2*zeta*omega*v - omega^2*x + F*cos(omega_d*t): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| damped-driven-oscillator | quantum | Not realisable under stated constraints |  | der(v) = -2*zeta*omega*v - omega^2*x + F*cos(omega_d*t): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| lorenz | mechanical | Not realisable under stated constraints |  | der(x) = sigma*(y - x): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| lorenz | analogue | Not realisable under stated constraints |  | der(x) = sigma*(y - x): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| lorenz | digital | Not realisable under stated constraints |  | der(x) = sigma*(y - x): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
| lorenz | quantum | Not realisable under stated constraints |  | der(x) = sigma*(y - x): a sum or a constant term needs a differential or a reference source, outside this compiler's first class |
