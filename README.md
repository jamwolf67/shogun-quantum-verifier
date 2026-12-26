# SHŌGUN Quantum Verifier

**Independent equivalence checking for quantum circuits, built on Qiskit, with an MCP server so AI agents can use it.**

When an AI (or a person) generates or "optimizes" a quantum circuit, someone else should check that it still does the same thing. This tool answers one question — *do these two circuits implement the same operation?* — and, when they don't, it shows **where** they differ.

> Status: **prototype v0.7.0** (December 2026). Small, tested, honest about its limits. Progress — including failures — is logged publicly: <https://shogun-quantum-ai.netlify.app/bitacora.html>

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
- **Three-valued verdict** (`veredicto`): `"equivalentes"` and `"distintos"` are certified; everything else is `"inconcluso"`. A difference larger than the tolerance `tol` but not larger than `inconclusive_threshold` (default 1e-4) is a **grey zone**: `equivalentes: null`, `certificado: false`, with `desviacion_maxima` and a warning. It may be rounding or a small real change (an intentional `rz(1e-5)` lands here), so the tool does not decide. Norms: max entry of the matrix difference (exact), 2-norm of the output-state difference (sampling), radians of phase (reversible). Both values can be set: `verify_equivalence(a, b, tol=..., inconclusive_threshold=...)`.
- Non-unitary content is rejected, also inside user-defined gates (recursive check), as are circuits with unassigned parameters. Any other failure while simulating is reported as *unsupported*, never as a verdict. Barriers and delays are ignored (ideal model).
- **Transpiled circuits with a final layout**: if a transpiler removed final SWAPs and recorded the permutation in `final_layout`, the plain QASM text no longer contains it and the circuits are reported as different (correctly, as written). Apply the layout before comparing.

Performance example: a 1,002-qubit ripple-carry adder (3,001 gates) is checked in about a second (measured 0.8–1.1 s), and one extra CX is caught.

**Independent audit.** Version 0.3.0 was audited by a second AI (GPT), which found two real bugs: the strict global-phase option was ignored above 10 qubits, and random sampling could approve two different reversible circuits that differ only on rare inputs (17-qubit adversarial case). Both are fixed in 0.3.1 and kept as permanent tests.

## Public benchmark (QASMBench, v0.4.1; same figures re-run with v0.5.0)

Every circuit of the public [QASMBench](https://github.com/pnnl/QASMBench) suite (132 files, commit `357b942`) was optimized with Qiskit 2.6.3 (`optimization_level=3`, seed 1) and compared with the original. Then one two-qubit unitary gate (never a barrier or delay; seed 7) was removed from the optimized copy and compared again. Script and full results: `benchmark_qasmbench.py`, `benchmark_qasmbench_results.json`.

- **53 circuits evaluated**: **36 certified equivalent** (32 exact, 4 reversible exhaustive), **16 inconclusive** (6 reversible above 20 qubits and 9 sampling with no difference found; 1 exact in the numerical grey zone), **1 different** (Qiskit moved the final SWAPs into the layout; see above).
- **Mutations: 51 of 51 attributable mutations changed the verdict to "distintos"** (35 on a certified-equivalent base, 16 on an inconclusive base). The different circuit is excluded because it was already different before mutation; one circuit had no two-qubit gate.
- Not evaluated (79): 48 out of scope (more than 22 qubits and not reversible), 19 rejected as non-unitary, 9 whose QASM does not parse, 3 timed out (120 s).

The benchmark found **three flaws in 0.3.1**: numerical differences (2e-7 in `hhl_n7`, about 6e-5 in output distance for `qft_n18`) were certified as *different*, and a circuit with 65 resets (`square_root_n18`) received a verdict. 0.4.0 fixed them; an independent audit (GPT) then found that 0.4.0 labelled the grey zone as "compatible with rounding" (an intentional `rz(1e-5)` was called equal) and over-counted mutations (52/52). 0.4.1 makes the grey zone **inconclusive**, adds the three-valued verdict, and corrects the count. 42 tests.

## Compiled circuits: qubit layout (v0.7.0)

A circuit compiled for a device moves logical qubits to other wires, and routing can leave them on different wires at the end. Give the maps explicitly:

```python
r = verify_equivalence(logical, compiled, layout_b={"entrada": [3, 2, 4, 1, 0], "salida": [4, 1, 0, 3, 2]})
```

`entrada[i]` is the wire of the compiled circuit that holds logical qubit *i* at the start, `salida[i]` the wire that holds it at the end. Both keys are required and both must be bijections given as integers (bool, float, text, dict and set are rejected; lists, tuples and 1-D NumPy integer arrays are accepted), of the same size as the circuit; with `layout_b` the two circuits must have the same number of qubits (extra device qubits have no defined meaning yet and are rejected as unsupported). The verifier compares `U_log = P_salida⁻¹ · U_compiled · P_entrada`; with Qiskit, `initial_index_layout(filter_ancillas=True)` and `final_index_layout(filter_ancillas=True)` of `circuit.layout` give these lists. Circuits can also be passed as Qiskit `QuantumCircuit` objects (for example loaded from QPY), which keeps the global phase that exported QASM text may lose. Tested with non-involutive layouts, different start and end maps, the inverse map used by mistake, mutations after mapping, a 25-qubit reversible case (no differences found, not a proof: above 20 qubits) and the QCEC second opinion. For now `layout_b` is available in the Python API only; the MCP server does not expose it yet. 94 tests.

## Optional second opinion (v0.6.0, hardened in 0.6.1)

`verify_equivalence(a, b, second_opinion=True)` also runs [MQT QCEC](https://github.com/munich-quantum-toolkit/qcec) (TU Munich, MIT licence; `pip install "shogun-quantum-verifier[qcec]"`) and adds:

- `segunda_opinion`: QCEC's **native** verdict, unchanged (`equivalent`, `equivalent_up_to_global_phase`, `probably_equivalent`, `not_equivalent`, `no_information`, `timeout`…), its version, time and timeout, and the ancillas used.
- `contraste`: `coinciden` (both tools agree), `desacuerdo` (they contradict each other: look closely) or `sin_contraste` (one of them did not decide). A `probably_equivalent` is never turned into a proof, and our own `veredicto` is never changed by QCEC.
- QCEC runs with its default configuration and its own numerical tolerance; its `equivalent` ignores global phase (checked: I vs I·e^{0.5i}). So with `ignore_global_phase=False` only its `not_equivalent` counts as a contrast. `equivalent_up_to_phase`, `probably_*`, `timeout` and unknown verdicts give `sin_contraste`. Its timeout is cooperative, not a hard stop.
- If QCEC fails, our result is kept and the error is reported in `segunda_opinion`. The checkers QCEC actually used and their times are recorded.

Our verifier stays independent: QCEC is optional and only reported next to our result. 72 tests (QCEC tests are skipped if it is not installed).

## Changes in v0.5.0 (from testing third-party circuits)

- OpenQASM 2 files written by other tools may use `ccz` without declaring it: now accepted.
- Real circuits use **ancillas that start in |0⟩**: new option `verify_equivalence(a, b, ancillas=[...])`, in all three methods; only inputs with those qubits at 0 are compared, and the result says so.
- **Fixed flaw**: the sampling method's random preparation could leave a qubit untouched, missing differences that need that qubit active. Every free qubit now gets a random rotation. The QASMBench re-run gave identical verdicts. 48 tests.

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
