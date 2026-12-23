# SHŌGUN Quantum Verifier

**Independent equivalence checking for quantum circuits, built on Qiskit, with an MCP server so AI agents can use it.**

When an AI (or a person) generates or "optimizes" a quantum circuit, someone else should check that it still does the same thing. This tool answers one question — *do these two circuits implement the same operation?* — and, when they don't, it shows **where** they differ.

> Status: **prototype v0.3** (December 2026). Small, tested, honest about its limits. Progress — including failures — is logged publicly: <https://shogun-quantum-ai.netlify.app/bitacora.html>

## What it does

| Function | What it returns |
|---|---|
| `verify_equivalence(a, b, ignore_global_phase=True)` | Whether two OpenQASM 2/3 circuits are equivalent. If not, a **counterexample**: an input state and whether the difference shows in measurement probabilities or only as a relative phase. |
| `count_resources(circuit)` | Qubits, depth, total gates, two-qubit gates, T-count. |
| `verify_optimization(original, optimized)` | Checks the optimized circuit is still equivalent and reports the improvement in % (gates, two-qubit gates, T gates, depth). |

**Methods and limits**
- Up to **10 qubits**: exact check (full unitary comparison, with/without global phase).
- **Reversible circuits with phases** (adders, arithmetic, oracles; gates X, CX, CCX, MCX, SWAP, CSWAP, Z, S, T, P, RZ, CZ, CCZ, CP, CRZ): **up to 2000 qubits**, by tracking every input bit and its phase. Exhaustive (exact proof) up to 16 qubits; above that, 512 random inputs. Cross-checked against the exact method on hundreds of random circuits. Example: a 1,002-qubit ripple-carry adder (3,001 gates) is checked in under a second, and one extra CX is caught.
- **11–22 qubits (general circuits)**: randomized check — both circuits are applied to random entangled input states. A *"not equivalent"* answer is certain (with counterexample); an *"equivalent"* answer is statistical, and the result says so (`"metodo": "muestreo"`).
- Final measurements are ignored; mid-circuit measurements are not supported yet.

## Install

```bash
pip install "git+https://github.com/jamwolf67/shogun-quantum-verifier"
# with the MCP server for AI agents:
pip install "shogun-quantum-verifier[mcp] @ git+https://github.com/jamwolf67/shogun-quantum-verifier"
```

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

Verificador independiente de circuitos cuánticos: comprueba si dos circuitos hacen lo mismo y, si no, enseña el caso concreto en el que fallan. Exacto hasta 10 cúbits; circuitos reversibles con fases (sumadores, aritmética) hasta 2000 cúbits; circuitos generales por muestreo hasta 22. Los resultados del verificador están en español (`equivalentes`, `contraejemplo`, `metodo`…). Guía gratuita de IA y cuántica para gente de a pie: <https://shogun-quantum-ai.netlify.app/>

## License

Apache License 2.0.
