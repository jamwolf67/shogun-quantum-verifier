# SHŌGUN Quantum Verifier

**Independent equivalence checking for quantum circuits, built on Qiskit, with an MCP server so AI agents can use it.**

When an AI (or a person) generates or "optimizes" a quantum circuit, someone else should check that it still does the same thing. This tool answers one question — *do these two circuits implement the same operation?* — and, when they don't, it shows **where** they differ.

> Status: **prototype v0.4.0** (December 2026). Small, tested, honest about its limits. Progress — including failures — is logged publicly: <https://shogun-quantum-ai.netlify.app/bitacora.html>

## What it does

| Function | What it returns |
|---|---|
| `verify_equivalence(a, b, ignore_global_phase=True)` | Whether two OpenQASM 2/3 circuits are equivalent. If not, a **counterexample**: an input state and whether the difference shows in measurement probabilities or only as a relative phase. |
| `count_resources(circuit)` | Qubits, depth, total gates, two-qubit gates, T-count. |
| `verify_optimization(original, optimized)` | Checks the optimized circuit is still equivalent and reports the improvement in % (gates, two-qubit gates, T gates, depth). |

**Methods and limits** — every result says how it was obtained (`metodo`) and whether it is a proof (`certificado`).
- Up to **10 qubits**: exact check (full unitary comparison, with or without global phase). `certificado: true`.
- **Reversible circuits with phases** (adders, arithmetic, oracles — X, CX, CCX, MCX, SWAP, CSWAP, Z, S, T, P, RZ, CZ, CCZ, CP, CRZ, and any small custom gate whose real matrix only permutes basis states and adds phases):
  - up to **20 qubits**: every input is tried → exact proof (`certificado: true`);
  - **21–2000 qubits**: random inputs **plus targeted inputs** that activate every controlled gate of both circuits. A difference found is certain; if none is found the state is *"sin diferencias detectadas (no es una prueba)"* and `certificado: false`.
- **11–22 qubits, general circuits**: randomized check with random states; `certificado: false` when no difference is found.
- `verify_optimization` only reports `valida: true` when equivalence is certified.
- Final measurements are ignored. Circuits with **resets, mid-circuit measurements or classical conditions are rejected** with a clear error: they are not unitary, so no reliable verdict is possible.
- **Rounding noise**: if the only difference is numerical (≤ 1e-4, typical of optimizers that re-synthesize gates), the result is `equivalentes: true`, `certificado: false`, with the measured `desviacion_maxima` and a state saying it is compatible with rounding. Real differences above that level are reported as certain.
- **Transpiled circuits with a final layout**: if a transpiler removed final SWAPs and recorded the permutation in `final_layout`, the plain QASM text no longer contains it and the circuits are reported as different (correctly, as written). Apply the layout before comparing.

Performance example: a 1,002-qubit ripple-carry adder (3,001 gates) is checked in about a second (measured 0.8–1.1 s), and one extra CX is caught.

**Independent audit.** Version 0.3.0 was audited by a second AI (GPT), which found two real bugs: the strict global-phase option was ignored above 10 qubits, and random sampling could approve two different reversible circuits that differ only on rare inputs (17-qubit adversarial case). Both are fixed in 0.3.1 and kept as permanent tests.

## Public benchmark (QASMBench, v0.4.0)

Every circuit of the public [QASMBench](https://github.com/pnnl/QASMBench) suite (132 files, small/medium/large) was optimized with Qiskit (`optimization_level=3`) and compared with the original, then a mutated copy with one two-qubit gate removed was compared too. Results:

- **53 circuits verified**: 36 with a proof (32 exact, 4 reversible exhaustive) and 16 with no difference found (not a proof; reversible up to 433 qubits and sampling up to 22). 1 reported as different: Qiskit moved the final SWAPs into the layout (see above).
- **Mutations caught: 52 of 52.**
- Not checked: 48 out of scope (more than 22 qubits and not reversible), 19 rejected as non-unitary, 9 with QASM that does not parse, 3 timed out (120 s).

The benchmark found **three flaws in 0.3.1**, all fixed in 0.4.0 with permanent tests: rounding noise of 2e-7 (`hhl_n7`) and 1e-9 infidelity (`qft_n18`) were certified as *different*, and a circuit with 65 resets (`square_root_n18`) received a verdict it should never have had.

## Real-world check

The Bell circuit that IBM’s transpiler produced for the real `ibm_kingston` processor (rz, sx, cz, with physical qubits, barrier and measurements) is verified equivalent to the textbook H + CX circuit, up to a global phase of 3π/4.

## Example

```python
from shogun_quantum_verifier import verify_equivalence

H = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\n'
print(verify_equivalence(H + "cz q[0],q[1];", H))
# -> not equivalent: same probabilities in the 0/1 basis, but they differ by a relative phase
```

## MCP server (for AI agents)

```bash
shogun-quantum-verifier-mcp   # stdio server exposing: verificar_equivalencia, contar_recursos, verificar_optimizacion
```

## Tests

```bash
pip install -e ".[test]" && pytest test_verifier.py
```

## Why

SHŌGUN QUANTUM AI is a learning lab run by one person with no technical background, working with AI to learn quantum computing from scratch. The principle behind this tool: **the AI that creates a circuit should not be the one that approves it.**

---

### En español

Verificador independiente de circuitos cuánticos: comprueba si dos circuitos hacen lo mismo y, si no, enseña el caso concreto en el que fallan. Exacto hasta 10 cúbits; circuitos reversibles con fases (sumadores, aritmética): prueba exacta hasta 20 cúbits y búsqueda de diferencias hasta 2000 (sin certificar); circuitos generales por muestreo hasta 22. Los resultados del verificador están en español (`equivalentes`, `contraejemplo`, `metodo`…). Guía gratuita de IA y cuántica para gente de a pie: <https://shogun-quantum-ai.netlify.app/>

## License

Apache License 2.0.
