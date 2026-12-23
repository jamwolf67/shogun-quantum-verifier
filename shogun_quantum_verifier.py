"""SHŌGUN Quantum Verifier: independent equivalence checking for quantum circuits.

English API (aliases of the Spanish originals):
    verify_equivalence(a, b, ignore_global_phase=True)  -> dict
    count_resources(circuit)                              -> dict
    verify_optimization(original, optimized)              -> dict
Circuits are OpenQASM 2 or 3 strings. Exact check up to 10 qubits; reversible/phase circuits
(adders, arithmetic, oracles) up to 2000 qubits; randomized check for general circuits up to 22.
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
        qc = qasm3.loads(t) if t.startswith("OPENQASM 3") else qasm2.loads(t, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)
    except Exception as e:
        raise ValueError(f"QASM no válido: {e}") from None
    qc = qc.remove_final_measurements(inplace=False)
    if qc.num_qubits > limite:
        raise ValueError(f"{qc.num_qubits} cúbits: el máximo es {limite}")
    return qc

def recursos(texto):
    qc = cargar(texto, 2000) if isinstance(texto, str) else texto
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


# ---- v0.3: modo reversible (clásico + fases), cientos de cúbits ----
MAX_QUBITS_REVERSIBLE = 2000
_DIAG1 = {"z": np.pi, "s": np.pi / 2, "sdg": -np.pi / 2, "t": np.pi / 4, "tdg": -np.pi / 4}

def _es_reversible(qc):
    """True si el circuito solo usa operaciones clásicas reversibles y fases diagonales."""
    for ins in qc.data:
        n = ins.operation.name
        if n in ("barrier", "id", "delay") or n in _DIAG1 or n.startswith("mcx") or n in (
            "x", "cx", "ccx", "swap", "cswap", "p", "u1", "rz", "cz", "ccz", "cp", "cu1", "crz"):
            continue
        return False
    return True

def _simular_reversible(qc, bits):
    """bits: matriz (muestras, n) de 0/1. Devuelve (bits_salida, fase) aplicando el circuito
    a cada estado de la base. Válido para circuitos reversibles con fases diagonales."""
    b = bits.copy().astype(np.uint8)
    fase = np.full(b.shape[0], float(qc.global_phase))
    idx = {q: i for i, q in enumerate(qc.qubits)}
    for ins in qc.data:
        op, qs = ins.operation, [idx[q] for q in ins.qubits]
        n = op.name
        prm = [float(x) for x in op.params] if op.params else []
        if n in ("barrier", "id", "delay"):
            continue
        cs = getattr(op, "ctrl_state", None)
        def ctrl(cq):
            m = np.ones(b.shape[0], dtype=bool)
            for k, c in enumerate(cq):
                want = 1 if cs is None else (cs >> k) & 1
                m &= b[:, c] == want
            return m
        if n == "x": b[:, qs[0]] ^= 1
        elif n == "cx" or n == "ccx" or n.startswith("mcx"):
            m = ctrl(qs[:-1]); b[m, qs[-1]] ^= 1
        elif n == "swap": b[:, [qs[0], qs[1]]] = b[:, [qs[1], qs[0]]]
        elif n == "cswap":
            m = ctrl(qs[:1]); t = b[m][:, [qs[2], qs[1]]]; b[np.ix_(m, [qs[1], qs[2]])] = t
        elif n in _DIAG1: fase += _DIAG1[n] * b[:, qs[0]]
        elif n in ("p", "u1"): fase += prm[0] * b[:, qs[0]]
        elif n == "rz": fase += prm[0] * (b[:, qs[0]] - 0.5)
        elif n in ("cz", "ccz"): fase += np.pi * ctrl(qs[:-1]) * b[:, qs[-1]]
        elif n in ("cp", "cu1"): fase += prm[0] * ctrl(qs[:-1]) * b[:, qs[-1]]
        elif n == "crz": fase += prm[0] * ctrl(qs[:1]) * (b[:, qs[1]] - 0.5)
        else: raise ValueError(f"puerta no admitida en modo reversible: {n}")
    return b, fase

def equivalencia_reversible(a, b, muestras=512, semilla=631, tol=1e-7):
    """Verificación para circuitos reversibles con fases (sumadores, aritmética, oráculos):
    hasta 2000 cúbits. Exhaustiva (prueba exacta) hasta 16 cúbits; por encima, entradas aleatorias.
    Comprueba la salida bit a bit y la fase relativa de cada entrada."""
    qa, qb = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
    n = qa.num_qubits
    if n != qb.num_qubits:
        return {"equivalentes": False, "metodo": "reversible", "motivo": f"distinto número de cúbits ({n} frente a {qb.num_qubits})"}
    if not (_es_reversible(qa) and _es_reversible(qb)):
        raise ValueError("algún circuito usa puertas no reversibles (p. ej. H): usa verify_equivalence")
    if n <= 16:
        ent = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1).astype(np.uint8); exhaustivo = True
    else:
        rng = np.random.default_rng(semilla)
        ent = rng.integers(0, 2, size=(muestras, n), dtype=np.uint8)
        ent[0] = 0; ent[1] = 1; exhaustivo = False
    oa, fa = _simular_reversible(qa, ent)
    ob, fb = _simular_reversible(qb, ent)
    def etiqueta(v): return "|" + "".join(str(int(x)) for x in v[::-1]) + ">"
    malas = np.where((oa != ob).any(axis=1))[0]
    if len(malas):
        k = malas[0]
        return {"equivalentes": False, "metodo": "reversible", "cubits": n, "exhaustivo": exhaustivo,
                "entradas_probadas": int(len(ent)), "entradas_que_fallan": int(len(malas)),
                "contraejemplo": {"entrada": etiqueta(ent[k]), "tipo": "salida distinta",
                                  "salida_a": etiqueta(oa[k]), "salida_b": etiqueta(ob[k])}}
    d = np.angle(np.exp(1j * (fb - fa)))
    dif = np.abs(np.angle(np.exp(1j * (d - d[0]))))
    if (dif > tol).any():
        k = int(np.argmax(dif > tol))
        return {"equivalentes": False, "metodo": "reversible", "cubits": n, "exhaustivo": exhaustivo,
                "entradas_probadas": int(len(ent)),
                "contraejemplo": {"entrada": etiqueta(ent[k]), "tipo": "misma salida pero distinta fase relativa",
                                  "diferencia_fase_radianes": round(float(d[k] - d[0]), 8)}}
    return {"equivalentes": True, "metodo": "reversible", "cubits": n, "exhaustivo": exhaustivo,
            "entradas_probadas": int(len(ent)), "fase_global_radianes": round(float(d[0]), 8),
            "nota": "Prueba exacta (todas las entradas)." if exhaustivo else "Comprobación con entradas aleatorias: si dice «distintos» es seguro."}

def verificar(a, b, ignorar_fase_global=True):
    """Elige método: exacto hasta 10 cúbits; reversible (clásico+fases) hasta 2000; muestreo hasta 22."""
    qa, qb = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
    n = max(qa.num_qubits, qb.num_qubits)
    if n <= MAX_QUBITS:
        r = equivalencia(a, b, ignorar_fase_global); r["metodo"] = "exacto"; return r
    if _es_reversible(qa) and _es_reversible(qb):
        return equivalencia_reversible(a, b)
    if n > MAX_QUBITS_MUESTREO:
        raise ValueError(f"{n} cúbits: para circuitos no reversibles el máximo es {MAX_QUBITS_MUESTREO}")
    return equivalencia_muestreo(a, b)


# ---- English API ----
__version__ = "0.3.0"

def verify_equivalence(circuit_a, circuit_b, ignore_global_phase=True):
    return verificar(circuit_a, circuit_b, ignore_global_phase)

def count_resources(circuit):
    return recursos(circuit)

def verify_optimization(original, optimized):
    return verificar_optimizacion(original, optimized)

__all__ = ["verify_equivalence", "count_resources", "verify_optimization",
           "equivalencia", "equivalencia_muestreo", "equivalencia_reversible", "verificar", "recursos", "verificar_optimizacion"]
