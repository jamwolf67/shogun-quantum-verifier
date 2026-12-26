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
UMBRAL_INCONCLUSO = 1e-4  # zona gris: diferencias entre tol y este umbral → veredicto «inconcluso» (no se afirma nada)
_ADVERTENCIA_GRIS = ("la diferencia es mayor que la tolerancia pero menor que el umbral: puede ser redondeo "
                     "o una diferencia real pequeña; el verificador no decide")

from qiskit.circuit.library import CCZGate as _CCZ
# qelib1 clásico + puertas que exportan otras herramientas sin declararlas (p. ej. PyZX escribe «ccz»)
_INSTR_QASM2 = tuple(qasm2.LEGACY_CUSTOM_INSTRUCTIONS) + (qasm2.CustomInstruction("ccz", 0, 3, _CCZ, builtin=True),)

def cargar(texto, limite=None):
    """Acepta texto OpenQASM 2/3 o un QuantumCircuit de Qiskit (por ejemplo leído de QPY).
    Pasar el objeto conserva la fase global, que el texto QASM puede perder al exportar."""
    limite = limite or MAX_QUBITS
    if isinstance(texto, QuantumCircuit):
        qc = texto.copy()
    else:
        t = texto.strip()
        try:
            qc = qasm3.loads(t) if t.startswith("OPENQASM 3") else qasm2.loads(t, custom_instructions=_INSTR_QASM2)
        except Exception as e:
            raise ValueError(f"QASM no válido: {e}") from None
    qc = qc.remove_final_measurements(inplace=False)
    no_unitarias = sorted(_no_unitarias(qc))
    if no_unitarias:
        raise ValueError("el circuito contiene operaciones no unitarias (" + ", ".join(no_unitarias) +
                         "): reinicios, medidas intermedias, condiciones o control de flujo. El verificador compara operaciones unitarias y no puede dar un resultado fiable")
    if qc.parameters:
        raise ValueError("el circuito tiene parámetros sin valor (" + ", ".join(sorted(p.name for p in qc.parameters)) + "): asigna valores antes de verificar")
    if qc.num_qubits > limite:
        raise ValueError(f"{qc.num_qubits} cúbits: el máximo es {limite}")
    return qc

def _no_unitarias(qc, prof=0):
    """Busca, también dentro de puertas definidas por el usuario, operaciones que no son unitarias."""
    from qiskit.circuit import ControlFlowOp, Measure, Reset
    malas = set()
    for ins in qc.data:
        op = ins.operation
        if isinstance(op, (Measure, Reset)) or op.name in ("measure", "reset", "store", "initialize"):
            malas.add(op.name)
        elif isinstance(op, ControlFlowOp):
            malas.add(op.name)
        elif getattr(op, "condition", None) is not None:
            malas.add(op.name + " condicionada")
        elif prof < 20 and getattr(op, "definition", None) is not None and op.name not in _NATIVAS:
            malas |= _no_unitarias(op.definition, prof + 1)
    return malas

_NATIVAS = set(qasm2.LEGACY_CUSTOM_INSTRUCTIONS and [c.name for c in qasm2.LEGACY_CUSTOM_INSTRUCTIONS]) | {
    "x", "y", "z", "h", "s", "sdg", "t", "tdg", "sx", "sxdg", "rx", "ry", "rz", "p", "u", "u1", "u2", "u3",
    "cx", "cy", "cz", "ch", "swap", "ccx", "cswap", "crx", "cry", "crz", "cp", "cu1", "cu3", "rxx", "rzz", "id", "barrier", "delay"}

def _veredicto(r):
    if r.get("certificado") and r.get("equivalentes") is True:
        r["veredicto"] = "equivalentes"
    elif r.get("certificado") and r.get("equivalentes") is False:
        r["veredicto"] = "distintos"
    else:
        r["veredicto"] = "inconcluso"
    return r

def _gris(r, dev, tol, umbral, que="diferencia numérica"):
    r.update(equivalentes=None, certificado=False, desviacion_maxima=float(f"{dev:.3g}"),
             estado=f"inconcluso: {que} de {dev:.1e}, entre la tolerancia ({tol:g}) y el umbral ({umbral:g})",
             advertencia=_ADVERTENCIA_GRIS)
    return r

def recursos(texto):
    qc = cargar(texto, 2000) if isinstance(texto, str) else texto
    ops = dict(qc.count_ops())
    dos = sum(1 for i in qc.data if i.operation.num_qubits == 2)
    t = ops.get("t", 0) + ops.get("tdg", 0)
    return {"cubits": qc.num_qubits, "profundidad": qc.depth(), "puertas": int(sum(ops.values())),
            "puertas_2_cubits": dos, "puertas_T": t, "detalle": {k: int(v) for k, v in ops.items()}}

def _bits(i, n): return format(i, f"0{n}b")

def _validar_ancillas(ancillas, n):
    an = tuple(sorted(set(int(x) for x in (ancillas or ()))))
    if any(not 0 <= x < n for x in an):
        raise ValueError(f"ancillas fuera de rango (el circuito tiene {n} cúbits)")
    if len(an) >= n:
        raise ValueError("al menos un cúbit debe ser de entrada libre")
    return an

def _nota_ancillas(r, an):
    if an:
        r["ancillas_a_cero"] = list(an)
        r["nota_ancillas"] = "solo se comparan entradas con esos cúbits en |0>; con otras entradas los circuitos pueden diferir"
    return r

def equivalencia(a, b, ignorar_fase_global=True, tol=1e-8, umbral_inconcluso=UMBRAL_INCONCLUSO, ancillas=()):
    qa, qb = cargar(a), cargar(b)
    if qa.num_qubits != qb.num_qubits:
        return {"equivalentes": False, "motivo": f"distinto número de cúbits ({qa.num_qubits} frente a {qb.num_qubits})"}
    UA, UB = Operator(qa).data, Operator(qb).data
    n = qa.num_qubits
    an = _validar_ancillas(ancillas, n)
    cols = [i for i in range(2 ** n) if not any((i >> q) & 1 for q in an)]
    ua, ub = UA[:, cols], UB[:, cols]
    # fase relativa entre las dos matrices (si son iguales salvo fase)
    k = np.unravel_index(np.argmax(np.abs(ua)), ua.shape)
    fase = ub[k] / ua[k] if abs(ua[k]) > tol else 1
    fase = fase / abs(fase) if abs(fase) > tol else 1
    igual_estricto = np.allclose(ua, ub, rtol=0, atol=tol)
    igual_fase = np.allclose(ua * fase, ub, rtol=0, atol=tol)
    fid = float(abs(np.vdot(ua, ub)) ** 2 / len(cols) ** 2)
    ok = igual_fase if ignorar_fase_global else igual_estricto
    r = {"equivalentes": bool(ok), "fidelidad_proceso": round(fid, 10), "cubits": n,
         "iguales_sin_fase_global": bool(igual_fase), "iguales_exactos": bool(igual_estricto)}
    if igual_fase and not igual_estricto:
        r["fase_global_radianes"] = round(float(np.angle(fase)), 10)
    r["certificado"] = True
    dev = float(np.abs(ua * (fase if ignorar_fase_global else 1) - ub).max())
    r["desviacion_maxima"] = float(f"{dev:.3g}")
    if not ok and dev <= umbral_inconcluso:
        return _gris(r, dev, tol, umbral_inconcluso)
    if not ok:
        if igual_fase and not ignorar_fase_global:
            r["contraejemplo"] = {"tipo": "difieren solo en la fase global (invisible en cualquier medición)",
                                  "fase_global_radianes": round(float(np.angle(fase)), 10)}
            return r
        for i in range(len(cols)):
            sa, sb = ua[:, i], ub[:, i]
            if not np.allclose(np.abs(sa), np.abs(sb), rtol=0, atol=1e-6):
                r["contraejemplo"] = {"entrada": "|" + _bits(cols[i], n) + ">", "tipo": "probabilidades distintas al medir",
                                      "salida_a": _resumen(sa, n), "salida_b": _resumen(sb, n)}
                break
        else:
            ref = None
            for i in range(len(cols)):
                k = int(np.argmax(np.abs(ua[:, i])))
                rel = ub[k, i] / ua[k, i]
                if ref is None:
                    ref, i0 = rel, i
                elif abs(rel / abs(rel) - ref / abs(ref)) > 1e-6:
                    v = np.zeros(2 ** n, dtype=complex); v[cols[i0]] = v[cols[i]] = 1 / np.sqrt(2)
                    oa, ob = UA @ v, UB @ v
                    r["contraejemplo"] = {
                        "entrada": f"(|{_bits(cols[i0], n)}> + |{_bits(cols[i], n)}>)/√2",
                        "tipo": "difieren por fase relativa entre entradas",
                        "diferencia_fase_radianes": round(float(np.angle((rel / abs(rel)) / (ref / abs(ref)))), 8),
                        "salida_a": _resumen(oa, n), "salida_b": _resumen(ob, n)}
                    break
            else:
                r["contraejemplo"] = {"tipo": "difieren por fase relativa", "nota": "dentro de una misma entrada"}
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
    cert = eq.get("certificado", True)
    return {"valida": bool(eq["equivalentes"] and cert), "certificada": cert,
            "estado": ("válida (prueba exacta)" if eq["equivalentes"] and cert else
                       "sin diferencias detectadas, NO certificada" if eq["equivalentes"] else
                       "inconclusa, NO certificada" if eq["equivalentes"] is None else "NO válida"),
            "equivalencia": eq, "recursos_original": ra, "recursos_optimizado": rb,
            "mejora_pct": {c: mejora(c) for c in ("puertas", "puertas_2_cubits", "puertas_T", "profundidad")}}


def equivalencia_muestreo(a, b, muestras=8, semilla=631, tol=1e-7, ignorar_fase_global=True, umbral_inconcluso=UMBRAL_INCONCLUSO, ancillas=()):
    """Para circuitos grandes (hasta 22 cúbits): aplica ambos circuitos a estados aleatorios
    (de Haar en cada cúbit, con entrelazado previo) y compara salidas salvo fase global.
    No es una prueba matemática: si dice 'distintos' es seguro (con contraejemplo);
    si dice 'equivalentes', la probabilidad de error es despreciable para circuitos genéricos."""
    from qiskit.circuit.random import random_circuit
    qa, qb = cargar(a, MAX_QUBITS_MUESTREO), cargar(b, MAX_QUBITS_MUESTREO)
    n = qa.num_qubits
    if n != qb.num_qubits:
        return {"equivalentes": False, "metodo": "muestreo", "motivo": f"distinto número de cúbits ({n} frente a {qb.num_qubits})"}
    an = _validar_ancillas(ancillas, n)
    libres = [q for q in range(n) if q not in an]
    rng = np.random.default_rng(semilla)
    fases, dmax, kmax, ref = [], 0.0, 0, None
    for k in range(muestras):
        sub = random_circuit(len(libres), depth=3, seed=int(rng.integers(1 << 30))).remove_final_measurements(inplace=False)
        prep = QuantumCircuit(n)
        for q in libres:  # rotación aleatoria en TODOS los cúbits libres (random_circuit puede dejar alguno sin tocar)
            th, ph, la = rng.uniform(0, 2 * np.pi, 3)
            prep.u(float(np.arccos(1 - 2 * rng.uniform()) ), float(ph), float(la), q)
        prep.compose(sub, qubits=libres, inplace=True)
        sa = Statevector(prep).evolve(qa).data
        sb = Statevector(prep).evolve(qb).data
        sol = np.vdot(sa, sb)
        if abs(abs(sol) - 1) > umbral_inconcluso:
            return {"equivalentes": False, "metodo": "muestreo", "certificado": True, "cubits": n, "muestras_usadas": k + 1,
                    "solapamiento": round(float(abs(sol)), 10),
                    "contraejemplo": {"tipo": "estado de entrada aleatorio", "semilla_preparacion": int(semilla), "indice_muestra": k}}
        if ref is None:
            ref = sol / abs(sol)
        d = float(np.linalg.norm(sb - ref * sa))
        if d > dmax:
            dmax, kmax = d, k
        fases.append(np.angle(sol))
    base = {"metodo": "muestreo", "cubits": n, "muestras": muestras, "semilla_preparacion": int(semilla)}
    if dmax > umbral_inconcluso:
        return {"equivalentes": False, "certificado": True, **base, "desviacion_maxima": float(f"{dmax:.3g}"),
                "motivo": "las salidas difieren para algún estado de entrada (alineada la fase de la primera muestra)",
                "contraejemplo": {"tipo": "estado de entrada aleatorio", "semilla_preparacion": int(semilla), "indice_muestra": kmax,
                                  "distancia_entre_salidas": float(f"{dmax:.3g}")}}
    if dmax > tol:
        r = _gris(dict(base), dmax, tol, umbral_inconcluso, "distancia entre salidas")
        r["indice_muestra"] = kmax
        return r
    fg = abs(float(np.angle(np.exp(1j * fases[0]))))
    if not ignorar_fase_global and fg > umbral_inconcluso:
        return {"equivalentes": False, "certificado": True, **base,
                "contraejemplo": {"tipo": "difieren solo en la fase global", "fase_global_radianes": round(float(fases[0]), 8)}}
    if not ignorar_fase_global and fg > tol:
        return _gris(dict(base), fg, tol, umbral_inconcluso, "fase global")
    estado = "sin diferencias detectadas (no es una prueba)"
    return {"equivalentes": True, "certificado": False, "estado": estado,
            "metodo": "muestreo", "cubits": n, "muestras": muestras, "desviacion_maxima": float(f"{dmax:.3g}"),
            "fase_global_radianes": round(float(fases[0]), 8),
            "nota": "Comprobación estadística con estados aleatorios, no prueba exacta."}


# ---- v0.3.1: modo reversible (clásico + fases), cientos de cúbits ----
from qiskit.circuit.library import (XGate, CXGate, CCXGate, C3XGate, C4XGate, MCXGate, SwapGate, CSwapGate,
                                    ZGate, SGate, SdgGate, TGate, TdgGate, PhaseGate, U1Gate, RZGate,
                                    CZGate, CCZGate, CPhaseGate, CU1Gate, CRZGate, IGate, MCPhaseGate)
from qiskit.circuit import Barrier, Delay

MAX_QUBITS_REVERSIBLE = 2000
MAX_QUBITS_EXHAUSTIVO = 20   # 2^20 ≈ 1 millón de entradas: prueba exacta
_DIAG1 = {ZGate: np.pi, SGate: np.pi / 2, SdgGate: -np.pi / 2, TGate: np.pi / 4, TdgGate: -np.pi / 4}
_XLIKE = (XGate, CXGate, CCXGate, C3XGate, C4XGate, MCXGate)
_PHASE_CTRL = (CZGate, CCZGate)
_PHASE_PARAM_CTRL = (CPhaseGate, CU1Gate, MCPhaseGate)
_NEUTRAL = (Barrier, Delay, IGate)
_ADMITIDAS = _XLIKE + (SwapGate, CSwapGate, PhaseGate, U1Gate, RZGate, CRZGate) + _PHASE_CTRL + _PHASE_PARAM_CTRL + _NEUTRAL + tuple(_DIAG1)


_MAX_CUBITS_PUERTA_PROPIA = 10
_tablas = {}

def _tabla_monomial(op):
    """Para una puerta propia pequeña, calcula su matriz real y comprueba si solo permuta estados
    de la base y añade fases. Devuelve (destino, fase) por índice local, o None si no lo es."""
    if op.num_qubits > _MAX_CUBITS_PUERTA_PROPIA or getattr(op, "definition", None) is None and not hasattr(op, "to_matrix"):
        return None
    clave = (op.name, op.num_qubits, tuple(str(x) for x in op.params), id(getattr(op, "definition", None)))
    if clave in _tablas:
        return _tablas[clave]
    try:
        U = Operator(op).data
    except Exception:
        _tablas[clave] = None; return None
    dim = U.shape[0]; dest = np.empty(dim, dtype=np.int64); fas = np.empty(dim)
    for k in range(dim):
        col = U[:, k]; nz = np.where(np.abs(col) > 1e-9)[0]
        if len(nz) != 1 or abs(abs(col[nz[0]]) - 1) > 1e-9:
            _tablas[clave] = None; return None
        dest[k] = nz[0]; fas[k] = np.angle(col[nz[0]])
    inv = np.empty(dim, dtype=np.int64); inv[dest] = np.arange(dim)
    _tablas[clave] = (dest, fas, inv)
    return _tablas[clave]


def _es_reversible(qc):
    """True si el circuito solo usa puertas estándar clásicas reversibles y fases diagonales.
    Se reconocen por su tipo real de Qiskit, no por el nombre (una puerta propia llamada «cx» no cuenta)."""
    for ins in qc.data:
        op = ins.operation
        if not isinstance(op, _ADMITIDAS):
            if _tabla_monomial(op) is None:
                return False
            continue
        if isinstance(op, MCXGate) and op.num_ctrl_qubits != op.num_qubits - 1:
            return False   # variantes con cúbits auxiliares: no admitidas
    return True


def _aplicar(op, qs, b, fase, inversa=False):
    """Aplica una puerta reversible/diagonal a la matriz de bits b (muestras x n) y al vector de fases."""
    sgn = -1.0 if inversa else 1.0
    if isinstance(op, _NEUTRAL):
        return
    cs = getattr(op, "ctrl_state", None)
    nc = getattr(op, "num_ctrl_qubits", 0)

    def ctrl(cq):
        m = np.ones(b.shape[0], dtype=bool)
        for k, c in enumerate(cq):
            want = 1 if cs is None else (cs >> k) & 1
            m &= b[:, c] == want
        return m
    prm = [float(x) for x in op.params] if op.params else []
    I = lambda *c: isinstance(op, c)
    if I(XGate):
        b[:, qs[0]] ^= 1
    elif I(*_XLIKE):
        m = ctrl(qs[:-1]); b[m, qs[-1]] ^= 1
    elif I(CSwapGate):
        m = ctrl(qs[:1]); tmp = b[m][:, [qs[2], qs[1]]]; b[np.ix_(m, [qs[1], qs[2]])] = tmp
    elif I(SwapGate):
        b[:, [qs[0], qs[1]]] = b[:, [qs[1], qs[0]]]
    elif I(*_DIAG1):
        fase += sgn * next(v for c, v in _DIAG1.items() if isinstance(op, c)) * b[:, qs[0]]
    elif I(PhaseGate, U1Gate):
        fase += sgn * prm[0] * b[:, qs[0]]
    elif I(RZGate):
        fase += sgn * prm[0] * (b[:, qs[0]] - 0.5)
    elif I(*_PHASE_CTRL):
        fase += sgn * np.pi * ctrl(qs[:-1]) * b[:, qs[-1]]
    elif I(*_PHASE_PARAM_CTRL):
        fase += sgn * prm[0] * ctrl(qs[:-1]) * b[:, qs[-1]]
    elif I(CRZGate):
        fase += sgn * prm[0] * ctrl(qs[:1]) * (b[:, qs[1]] - 0.5)
    else:
        tab = _tabla_monomial(op)
        if tab is None:
            raise ValueError(f"puerta no admitida en modo reversible: {op.name}")
        dest, fas, inv = tab
        loc = np.zeros(b.shape[0], dtype=np.int64)
        for j, qq in enumerate(qs):
            loc |= b[:, qq].astype(np.int64) << j
        if inversa:
            nuevo = inv[loc]; fase -= fas[nuevo]
        else:
            nuevo = dest[loc]; fase += fas[loc]
        for j, qq in enumerate(qs):
            b[:, qq] = (nuevo >> j) & 1


def _simular_reversible(qc, bits):
    """Aplica el circuito a cada estado de la base. Devuelve (bits_salida, fase)."""
    b = bits.copy().astype(np.uint8)
    fase = np.full(b.shape[0], float(qc.global_phase))
    idx = {q: i for i, q in enumerate(qc.qubits)}
    for ins in qc.data:
        _aplicar(ins.operation, [idx[q] for q in ins.qubits], b, fase)
    return b, fase


def _invertir_prefijo(qc, k, estados):
    """Ejecuta al revés las k primeras puertas: da las entradas que llegan a 'estados' justo antes de la puerta k."""
    b = estados.copy().astype(np.uint8)
    fase = np.zeros(b.shape[0])
    idx = {q: i for i, q in enumerate(qc.qubits)}
    for ins in reversed(qc.data[:k]):
        _aplicar(ins.operation, [idx[q] for q in ins.qubits], b, fase, inversa=True)
    return b


def _entradas_dirigidas(qc, n, rng, por_puerta=3):
    """Para cada puerta con controles, fabrica entradas que la ACTIVAN en ese circuito:
    fija sus controles al valor que la dispara (resto al azar) y recorre el circuito hacia atrás."""
    idx = {q: i for i, q in enumerate(qc.qubits)}
    lotes = []
    for k, ins in enumerate(qc.data):
        op = ins.operation
        nc = getattr(op, "num_ctrl_qubits", 0)
        qs = [idx[q] for q in ins.qubits]
        if isinstance(op, (CZGate, CCZGate, CPhaseGate, CU1Gate, MCPhaseGate)):
            cq = qs          # en fases controladas, todos los cúbits actúan como control
        elif nc:
            cq = qs[:nc]
        else:
            continue
        cs = getattr(op, "ctrl_state", None)
        est = rng.integers(0, 2, size=(por_puerta, n), dtype=np.uint8)
        for j, c in enumerate(cq):
            est[:, c] = 1 if (cs is None or j >= nc) else (cs >> j) & 1
        lotes.append(_invertir_prefijo(qc, k, est))
    return np.concatenate(lotes) if lotes else np.zeros((0, n), dtype=np.uint8)


def equivalencia_reversible(a, b, muestras=512, semilla=631, tol=1e-7, ignorar_fase_global=True, umbral_inconcluso=UMBRAL_INCONCLUSO, ancillas=()):
    """Verificación para circuitos reversibles con fases (sumadores, aritmética, oráculos), hasta 2000 cúbits.
    - Hasta 20 cúbits: exhaustiva (todas las entradas) → prueba exacta, 'certificado': True.
    - Más de 20: entradas aleatorias + entradas dirigidas que activan cada puerta controlada de ambos
      circuitos. Si encuentra una diferencia es seguro; si no, el estado es «sin diferencias detectadas»
      y 'certificado': False (no es una prueba)."""
    qa, qb = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
    n = qa.num_qubits
    if n != qb.num_qubits:
        return {"equivalentes": False, "certificado": True, "metodo": "reversible",
                "motivo": f"distinto número de cúbits ({n} frente a {qb.num_qubits})"}
    if not (_es_reversible(qa) and _es_reversible(qb)):
        raise ValueError("algún circuito usa puertas no reversibles (p. ej. H): usa verify_equivalence")

    def etiqueta(v): return "|" + "".join(str(int(x)) for x in v[::-1]) + ">"
    an = _validar_ancillas(ancillas, n)
    libres = np.array([q for q in range(n) if q not in an])
    m = len(libres)
    exhaustivo = m <= MAX_QUBITS_EXHAUSTIVO
    if exhaustivo:
        bloques = []
        for ini in range(0, 2 ** m, 1 << 16):
            r = np.arange(ini, min(ini + (1 << 16), 2 ** m))
            blk = np.zeros((len(r), n), dtype=np.uint8)
            blk[:, libres] = ((r[:, None] >> np.arange(m)) & 1).astype(np.uint8)
            bloques.append(blk)
    else:
        rng = np.random.default_rng(semilla)
        ale = rng.integers(0, 2, size=(muestras, n), dtype=np.uint8); ale[0] = 0; ale[1] = 1
        bloques = [ale, _entradas_dirigidas(qa, n, rng), _entradas_dirigidas(qb, n, rng)]
        if len(an):
            # las ancillas empiezan en |0>: se descartan entradas que no lo cumplan
            bloques = [blk[(blk[:, list(an)] == 0).all(axis=1)] for blk in bloques]
            bloques[0][:, list(an)] = 0
    total = 0; ref = None; malas = 0; primera = None; gris = 0.0
    for ent in bloques:
        if len(ent) == 0:
            continue
        total += len(ent)
        oa, fa = _simular_reversible(qa, ent)
        ob, fb = _simular_reversible(qb, ent)
        dif = np.where((oa != ob).any(axis=1))[0]
        if len(dif):
            malas += len(dif)
            if primera is None:
                k = dif[0]
                primera = {"entrada": etiqueta(ent[k]), "tipo": "salida distinta",
                           "salida_a": etiqueta(oa[k]), "salida_b": etiqueta(ob[k])}
            continue
        d = np.angle(np.exp(1j * (fb - fa)))
        if ref is None:
            ref = d[0]
        desv = np.abs(np.angle(np.exp(1j * (d - ref))))
        gris = max(gris, float(desv.max()) if len(desv) else 0.0)
        if primera is None and (desv > umbral_inconcluso).any():
            k = int(np.argmax(desv > umbral_inconcluso))
            primera = {"entrada": etiqueta(ent[k]), "tipo": "misma salida pero distinta fase relativa",
                       "diferencia_fase_radianes": round(float(d[k] - ref), 8)}
    base = {"metodo": "reversible", "cubits": n, "exhaustivo": exhaustivo, "entradas_probadas": int(total)}
    if primera is not None:
        out = {"equivalentes": False, "certificado": True, **base, "contraejemplo": primera}
        if malas:
            out["entradas_que_fallan"] = int(malas)
        return out
    if gris > tol:
        return _gris(dict(base), gris, tol, umbral_inconcluso, "diferencia de fase relativa")
    fg = abs(float(np.angle(np.exp(1j * ref))))
    if not ignorar_fase_global and tol < fg <= umbral_inconcluso:
        return _gris(dict(base), fg, tol, umbral_inconcluso, "fase global")
    if not ignorar_fase_global and fg > umbral_inconcluso:
        return {"equivalentes": False, "certificado": True, **base,
                "contraejemplo": {"tipo": "difieren solo en la fase global (invisible en cualquier medición)",
                                  "fase_global_radianes": round(float(ref), 8)}}
    if exhaustivo:
        return {"equivalentes": True, "certificado": True, "estado": "equivalentes (prueba exacta: todas las entradas)",
                **base, "fase_global_radianes": round(float(ref), 8)}
    return {"equivalentes": True, "certificado": False,
            "estado": "sin diferencias detectadas (no es una prueba)", **base,
            "fase_global_radianes": round(float(ref), 8),
            "nota": "Entradas aleatorias más entradas dirigidas que activan cada puerta controlada. "
                    "Una diferencia encontrada es segura; su ausencia no demuestra la equivalencia."}


def verificar(a, b, ignorar_fase_global=True, tol=None, umbral_inconcluso=UMBRAL_INCONCLUSO, ancillas=(), segunda_opinion=False,
              disposicion_b=None):
    """Elige método: exacto hasta 10 cúbits; reversible (clásico+fases) hasta 2000 (prueba exacta hasta 20);
    muestreo hasta 22 para circuitos generales.
    Resultado: 'veredicto' ∈ {"equivalentes", "distintos", "inconcluso"}; solo los dos primeros están certificados.
    tol: diferencia aceptada como igualdad (por defecto 1e-8 exacto, 1e-7 muestreo y reversible).
    umbral_inconcluso: diferencias entre tol y este valor dan «inconcluso»; por encima, «distintos».
    Norma: máximo |elemento| de la diferencia de matrices (exacto), norma 2 de la diferencia de salidas
    (muestreo) y radianes de fase (reversible)."""
    disp = None
    if disposicion_b is not None:
        if not isinstance(disposicion_b, dict) or "entrada" not in disposicion_b or "salida" not in disposicion_b:
            raise ValueError("layout_b necesita las dos claves, «entrada» y «salida»; no se supone ninguna")
        qa0, qb0 = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
        if qa0.num_qubits != qb0.num_qubits:
            raise ValueError(f"no soportado: con layout_b los dos circuitos deben tener los mismos cúbits "
                             f"({qa0.num_qubits} frente a {qb0.num_qubits}); los cúbits extra del compilado aún no tienen semántica definida")
        n0 = qb0.num_qubits
        disp = {"entrada": _validar_perm(disposicion_b["entrada"], n0, "entrada"),
                "salida": _validar_perm(disposicion_b["salida"], n0, "salida")}
        b = aplicar_disposicion(b, disp["entrada"], disp["salida"])
    qa, qb = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
    n = max(qa.num_qubits, qb.num_qubits)
    kw = {"ignorar_fase_global": ignorar_fase_global, "umbral_inconcluso": umbral_inconcluso, "ancillas": tuple(ancillas or ())}
    if tol is not None:
        kw["tol"] = tol
    if not 0 <= kw.get("tol", 0) <= umbral_inconcluso:
        raise ValueError("debe cumplirse 0 ≤ tol ≤ umbral_inconcluso")
    try:
        if n <= MAX_QUBITS:
            r = equivalencia(a, b, **kw); r["metodo"] = "exacto"
        elif _es_reversible(qa) and _es_reversible(qb):
            r = equivalencia_reversible(a, b, **kw)
        elif n > MAX_QUBITS_MUESTREO:
            raise ValueError(f"{n} cúbits: para circuitos no reversibles el máximo es {MAX_QUBITS_MUESTREO}")
        else:
            r = equivalencia_muestreo(a, b, **kw)
    except (ValueError, TimeoutError, MemoryError):
        raise
    except Exception as e:
        raise ValueError(f"circuito no soportado por el verificador ({type(e).__name__}: {e})") from None
    r = _veredicto(_nota_ancillas(r, _validar_ancillas(ancillas, n)))
    if disp:
        r["disposicion_b"] = disp
    if segunda_opinion:
        r["contraste"] = "sin_contraste"
        try:
            q = segunda_opinion_qcec(a, b, ancillas=ancillas)
        except Exception as e:  # la segunda opinión nunca invalida nuestro resultado
            q = {"disponible": True, "herramienta": "mqt.qcec", "error": f"{type(e).__name__}: {str(e)[:200]}"}
        r["segunda_opinion"] = q
        if q.get("disponible") and "veredicto_nativo" in q and "error" not in q:
            r["contraste"] = _coincidencia(r, q, ignorar_fase_global)
    return r


# ---- Disposición de cúbits (circuitos compilados para una máquina) ----
def _validar_perm(perm, n, nombre):
    """Solo enteros de verdad (int o enteros de NumPy); se rechazan bool, float y texto."""
    if isinstance(perm, np.ndarray):
        if perm.ndim != 1:
            raise ValueError(f"{nombre} debe ser una lista de enteros de una dimensión")
        perm = perm.tolist() if perm.dtype.kind in "iu" else list(perm)
    elif not isinstance(perm, (list, tuple)):  # dict, set, str, generadores…: sin orden definido o ambiguos
        raise ValueError(f"{nombre} debe ser una lista o tupla de enteros (se rechazan dict, set y texto)")
    salida_norm = []
    for x in perm:
        if isinstance(x, (bool, np.bool_)) or not isinstance(x, (int, np.integer)):
            raise ValueError(f"{nombre}: {x!r} no es un entero (se rechazan bool, float y texto)")
        salida_norm.append(int(x))
    if len(salida_norm) != n or sorted(salida_norm) != list(range(n)):
        raise ValueError(f"{nombre} debe ser una biyección de {n} cúbits (lista con 0..{n-1} sin repetir)")
    return salida_norm

def aplicar_disposicion(fisico, entrada, salida):
    """Devuelve el circuito LÓGICO equivalente a un circuito físico compilado.
    entrada[i] = cable físico donde está el cúbit lógico i al empezar; salida[i] = cable físico donde
    está al terminar. Matemáticamente U_log = P_salida^-1 · U_fis · P_entrada. La fase global se conserva."""
    qf = cargar(fisico, MAX_QUBITS_REVERSIBLE)
    n = qf.num_qubits
    entrada = _validar_perm(entrada, n, "entrada"); salida = _validar_perm(salida, n, "salida")
    log_de_fis = {f: i for i, f in enumerate(entrada)}          # cable físico -> índice lógico de partida
    ql = QuantumCircuit(n)
    ql.compose(qf, qubits=[log_de_fis[f] for f in range(n)], inplace=True)   # compose suma la fase global de qf
    # al final, el lógico i está en el cable renombrado log_de_fis[salida[i]]; se lleva al cable i con SWAP
    actual = list(range(n))                                     # actual[w] = qué valor (por cable de origen) hay en w
    origen = [log_de_fis[salida[i]] for i in range(n)]          # el lógico i está en el cable origen[i]
    pos = {v: w for w, v in enumerate(actual)}
    for i in range(n):
        w = pos[origen[i]]
        if w != i:
            ql.swap(i, w)
            vi, vw = actual[i], actual[w]; actual[i], actual[w] = vw, vi; pos[vw], pos[vi] = i, w
    return ql


# ---- Segunda opinión opcional: MQT QCEC (TU München) ----
def segunda_opinion_qcec(a, b, ancillas=(), timeout=60):
    """Compara con MQT QCEC (pip install mqt.qcec). Devuelve su veredicto NATIVO sin reinterpretarlo:
    equivalent, equivalent_up_to_global_phase, equivalent_up_to_phase, probably_equivalent,
    not_equivalent, probably_not_equivalent, no_information, timeout. No forma parte de nuestra prueba."""
    try:
        import importlib.metadata as _md
        from mqt import qcec
    except ImportError:
        return {"disponible": False, "motivo": "mqt.qcec no instalado (pip install mqt.qcec)"}
    from qiskit.circuit import QuantumRegister, AncillaRegister
    qa, qb = cargar(a, MAX_QUBITS_REVERSIBLE), cargar(b, MAX_QUBITS_REVERSIBLE)
    n = max(qa.num_qubits, qb.num_qubits)
    if qa.num_qubits != qb.num_qubits:
        return {"disponible": True, "herramienta": "mqt.qcec", "veredicto_nativo": "no_comparado", "motivo": "distinto número de cúbits"}
    an = _validar_ancillas(ancillas, n)
    def _con_ancillas(qc):  # mqt-core exige las ancillas al final: misma reordenación en ambos
        if not an:
            return qc
        libres = [i for i in range(n) if i not in an]
        qr, ar = QuantumRegister(len(libres), "q"), AncillaRegister(len(an), "anc")
        pos = {q: qr[k] for k, q in enumerate(libres)}; pos.update({q: ar[k] for k, q in enumerate(an)})
        nuevo = QuantumCircuit(qr, ar); nuevo.compose(qc, qubits=[pos[i] for i in range(n)], inplace=True)
        return nuevo
    import time as _t
    t0 = _t.time()
    res = qcec.verify(_con_ancillas(qa), _con_ancillas(qb), timeout=timeout)
    try:
        det = res.json(); comprobadores = [{k: c.get(k) for k in ("checker", "equivalence", "runtime")} for c in det.get("checkers", [])]
    except Exception:
        comprobadores = None
    return {"disponible": True, "herramienta": "mqt.qcec", "version": _md.version("mqt.qcec"),
            "veredicto_nativo": str(res.equivalence).split(".")[-1], "segundos": round(_t.time() - t0, 3),
            "timeout_s": timeout, "timeout_tipo": "cooperativo (no corta en seco)",
            "comprobadores": comprobadores, "ancillas_a_cero": list(an),
            "nota": "configuración por defecto de QCEC, con su propia tolerancia numérica; su «equivalent» ignora la fase global"}

def _coincidencia(r, q, ignorar_fase_global):
    """Tabla conservadora. QCEC 3.x ignora la fase global en su «equivalent» (comprobado: I frente a
    I·e^{0.5i} da «equivalent») y usa su propia tolerancia numérica; por eso en modo estricto solo
    «not_equivalent» sirve de contraste. Cualquier veredicto no reconocido → sin_contraste."""
    v = q.get("veredicto_nativo")
    nuestro = r.get("veredicto")
    if v not in ("equivalent", "equivalent_up_to_global_phase", "not_equivalent"):
        return "sin_contraste"          # probably_*, up_to_phase, no_information, timeout, desconocido
    if not ignorar_fase_global:
        if v == "not_equivalent":
            return "coinciden" if nuestro == "distintos" else ("desacuerdo" if nuestro == "equivalentes" else "sin_contraste")
        return "sin_contraste"          # QCEC no distingue la fase global
    if nuestro == "equivalentes":
        return "coinciden" if v != "not_equivalent" else "desacuerdo"
    if nuestro == "distintos":
        return "coinciden" if v == "not_equivalent" else "desacuerdo"
    return "sin_contraste"

# ---- English API ----
__version__ = "0.7.0"

def verify_equivalence(circuit_a, circuit_b, ignore_global_phase=True, tol=None, inconclusive_threshold=UMBRAL_INCONCLUSO, ancillas=(), second_opinion=False,
                       layout_b=None):
    """Returns a dict; read 'veredicto' ("equivalentes" | "distintos" | "inconcluso") and 'certificado'.
    'equivalentes' is True/False when certified, True when no difference was found without proof,
    and None in the numerical grey zone."""
    """layout_b: {"entrada": [...], "salida": [...]} for a compiled circuit B (see aplicar_disposicion)."""
    return verificar(circuit_a, circuit_b, ignore_global_phase, tol, inconclusive_threshold, ancillas, second_opinion, layout_b)

def count_resources(circuit):
    return recursos(circuit)

def verify_optimization(original, optimized):
    return verificar_optimizacion(original, optimized)

__all__ = ["aplicar_disposicion", "verify_equivalence", "count_resources", "verify_optimization",
           "equivalencia", "equivalencia_muestreo", "equivalencia_reversible", "verificar", "recursos", "verificar_optimizacion"]
