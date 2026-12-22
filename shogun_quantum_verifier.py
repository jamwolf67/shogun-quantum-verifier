"""SHŌGUN Quantum Verifier: independent equivalence checking for quantum circuits.

English API (aliases of the Spanish originals):
    verify_equivalence(a, b, ignore_global_phase=True)  -> dict
    count_resources(circuit)                              -> dict
    verify_optimization(original, optimized)              -> dict
Circuits are OpenQASM 2 or 3 strings. Exact check up to 10 qubits; randomized check up to 22.
"""

import numpy as np
from qiskit import QuantumCircuit, qasm2, qasm3
from qiskit.quantum_info import Operator, Statevector, process_fidelity

MAX_QUBITS = 10  # verificación exacta (matriz 2^n x 2^n): 10 cúbits ≈ 16 MB
MAX_QUBITS_MUESTREO = 22  # verificación por estados aleatorios (vector 2^n): 22 cúbits ≈ 64 MB

def cargar(texto, limite=None):
    limite = limite or MAX_QUBITS
    t = texto.strip()
    try:
        qc = qasm3.loads(t) if t.startswith("OPENQASM 3") else qasm2.loads(t)
    except Exception as e:
        raise ValueError(f"QASM no válido: {e}") from None
    qc = qc.remove_final_measurements(inplace=False)
    if qc.num_qubits > limite:
        raise ValueError(f"{qc.num_qubits} cúbits: el máximo es {limite}")
    return qc

def recursos(texto):
    qc = cargar(texto, MAX_QUBITS_MUESTREO) if isinstance(texto, str) else texto
    ops = dict(qc.count_ops())
    dos = sum(1 for i in qc.data if i.operation.num_qubits == 2)
    t = ops.get("t", 0) + ops.get("tdg", 0)
    return {"cubits": qc.num_qubits, "profundidad": qc.depth(), "puertas": int(sum(ops.values())),
            "puertas_2_cubits": dos, "puertas_T": t, "detalle": {k: int(v) for k, v in ops.items()}}

def _bits(i, n): return format(i, f"0{n}b")

def equivalencia(a, b, ignorar_fase_global=True, tol=1e-8):
    qa, qb = cargar(a), cargar(b)
    if qa.num_qubits != qb.num_qubits:
        return {"equivalentes": False, "motivo": f"distinto número de cúbits ({qa.num_qubits} frente a {qb.num_qubits})"}
    ua, ub = Operator(qa).data, Operator(qb).data
    n = qa.num_qubits
    # fase relativa entre las dos matrices (si son iguales salvo fase)
    k = np.unravel_index(np.argmax(np.abs(ua)), ua.shape)
    fase = ub[k] / ua[k] if abs(ua[k]) > tol else 1
    fase = fase / abs(fase) if abs(fase) > tol else 1
    igual_estricto = np.allclose(ua, ub, atol=tol)
    igual_fase = np.allclose(ua * fase, ub, atol=tol)
    fid = float(process_fidelity(Operator(qa), Operator(qb)))
    ok = igual_fase if ignorar_fase_global else igual_estricto
    r = {"equivalentes": bool(ok), "fidelidad_proceso": round(fid, 10), "cubits": n,
         "iguales_sin_fase_global": bool(igual_fase), "iguales_exactos": bool(igual_estricto)}
    if igual_fase and not igual_estricto:
        r["fase_global_radianes"] = round(float(np.angle(fase)), 10)
    if not ok:
        # contraejemplo: estado de la base computacional y, si hace falta, superposición
        for i in range(2 ** n):
            sa, sb = ua[:, i], ub[:, i]
            if not np.allclose(np.abs(sa), np.abs(sb), atol=1e-6):
                r["contraejemplo"] = {"entrada": "|" + _bits(i, n) + ">", "tipo": "probabilidades distintas al medir",
                                      "salida_a": _resumen(sa, n), "salida_b": _resumen(sb, n)}
                break
        else:
            # mismas probabilidades en base: la diferencia es de fase relativa; buscar entrada |+…+>-like
            plus = Statevector.from_label("+" * n)
            ha = plus.evolve(Operator(qa)).evolve(Operator(QuantumCircuit(n).compose(_h(n))))
            hb = plus.evolve(Operator(qb)).evolve(Operator(QuantumCircuit(n).compose(_h(n))))
            r["contraejemplo"] = {"entrada": "|" + "+" * n + ">", "tipo": "difieren por fase relativa (invisible midiendo en la base 0/1)",
                                  "salida_a_en_base_X": _resumen(ha.data, n), "salida_b_en_base_X": _resumen(hb.data, n)}
    return r

def _h(n):
    q = QuantumCircuit(n); q.h(range(n)); return q

def _resumen(vec, n, max_items=4):
    p = np.abs(vec) ** 2
    idx = [i for i in np.argsort(-p) if p[i] > 1e-9][:max_items]
    return {"|" + _bits(i, n)[::-1][::-1] + ">": round(float(p[i]), 6) for i in idx}

def verificar_optimizacion(original, optimizado):
    eq = verificar(original, optimizado)
    ra, rb = recursos(original), recursos(optimizado)
    def mejora(c): return round(100 * (ra[c] - rb[c]) / ra[c], 2) if ra[c] else 0.0
    return {"valida": eq["equivalentes"], "equivalencia": eq, "recursos_original": ra, "recursos_optimizado": rb,
            "mejora_pct": {c: mejora(c) for c in ("puertas", "puertas_2_cubits", "puertas_T", "profundidad")}}


def equivalencia_muestreo(a, b, muestras=8, semilla=631, tol=1e-7):
    """Para circuitos grandes (hasta 22 cúbits): aplica ambos circuitos a estados aleatorios
    (de Haar en cada cúbit, con entrelazado previo) y compara salidas salvo fase global.
    No es una prueba matemática: si dice 'distintos' es seguro (con contraejemplo);
    si dice 'equivalentes', la probabilidad de error es despreciable para circuitos genéricos."""
    from qiskit.circuit.random import random_circuit
    qa, qb = cargar(a, MAX_QUBITS_MUESTREO), cargar(b, MAX_QUBITS_MUESTREO)
    n = qa.num_qubits
    if n != qb.num_qubits:
        return {"equivalentes": False, "metodo": "muestreo", "motivo": f"distinto número de cúbits ({n} frente a {qb.num_qubits})"}
    rng = np.random.default_rng(semilla)
    fases = []
    for k in range(muestras):
        prep = random_circuit(n, depth=3, seed=int(rng.integers(1 << 30)))
        prep = prep.remove_final_measurements(inplace=False)
        sa = Statevector(prep).evolve(qa).data
        sb = Statevector(prep).evolve(qb).data
        sol = np.vdot(sa, sb)
        if abs(abs(sol) - 1) > tol:
            return {"equivalentes": False, "metodo": "muestreo", "cubits": n, "muestras_usadas": k + 1,
                    "solapamiento": round(float(abs(sol)), 10),
                    "contraejemplo": {"tipo": "estado de entrada aleatorio", "semilla_preparacion": int(semilla), "indice_muestra": k}}
        fases.append(np.angle(sol))
    if np.ptp(np.unwrap(fases)) > 1e-6:
        return {"equivalentes": False, "metodo": "muestreo", "cubits": n, "motivo": "la fase cambia según la entrada (fase relativa)"}
    return {"equivalentes": True, "metodo": "muestreo", "cubits": n, "muestras": muestras,
            "fase_global_radianes": round(float(fases[0]), 8),
            "nota": "Comprobación estadística, no prueba exacta. Para hasta 10 cúbits usar la exacta."}

def verificar(a, b, ignorar_fase_global=True):
    """Elige método: exacto hasta 10 cúbits, muestreo hasta 22."""
    n = max(cargar(a, MAX_QUBITS_MUESTREO).num_qubits, cargar(b, MAX_QUBITS_MUESTREO).num_qubits)
    if n <= MAX_QUBITS:
        r = equivalencia(a, b, ignorar_fase_global); r["metodo"] = "exacto"; return r
    return equivalencia_muestreo(a, b)


# ---- English API ----
__version__ = "0.2.0"

def verify_equivalence(circuit_a, circuit_b, ignore_global_phase=True):
    return verificar(circuit_a, circuit_b, ignore_global_phase)

def count_resources(circuit):
    return recursos(circuit)

def verify_optimization(original, optimized):
    return verificar_optimizacion(original, optimized)

__all__ = ["verify_equivalence", "count_resources", "verify_optimization",
           "equivalencia", "equivalencia_muestreo", "verificar", "recursos", "verificar_optimizacion"]
