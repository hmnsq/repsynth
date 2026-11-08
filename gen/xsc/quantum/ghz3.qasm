// © 1993–2026 Abhishek Choudhary. All rights reserved. AyeAI.
OPENQASM 3.0;
include "stdgates.inc";
qubit[3] q;
h q[0];
cx q[0], q[1];
cx q[1], q[2];

