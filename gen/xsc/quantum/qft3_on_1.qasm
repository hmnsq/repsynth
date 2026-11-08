// © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
OPENQASM 3.0;
include "stdgates.inc";
gate QFT _gate_q_0, _gate_q_1, _gate_q_2 {
  h _gate_q_2;
  cp(pi/2) _gate_q_2, _gate_q_1;
  cp(pi/4) _gate_q_2, _gate_q_0;
  h _gate_q_1;
  cp(pi/2) _gate_q_1, _gate_q_0;
  h _gate_q_0;
  swap _gate_q_0, _gate_q_2;
}
qubit[3] q;
x q[0];
QFT q[0], q[1], q[2];

