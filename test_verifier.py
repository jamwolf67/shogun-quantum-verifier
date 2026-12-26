import pytest
from shogun_quantum_verifier import verify_equivalence, count_resources, verify_optimization

H = 'OPENQASM 2.0;\ninclude "qelib1.inc";\n'
def q(n, body): return H + f"qreg q[{n}];\n" + body
def ghz(n): return q(n, "h q[0];\n" + "".join(f"cx q[{i}],q[{i+1}];\n" for i in range(n - 1)))

def test_xx_is_identity():
    assert verify_equivalence(q(1, "x q[0];\nx q[0];"), q(1, ""))["equivalentes"]

def test_hzh_is_x():
    assert verify_equivalence(q(1, "h q[0];\nz q[0];\nh q[0];"), q(1, "x q[0];"))["equivalentes"]

def test_cz_vs_identity_phase_counterexample():
    r = verify_equivalence(q(2, "cz q[0],q[1];"), q(2, ""))
    assert not r["equivalentes"] and "fase relativa" in r["contraejemplo"]["tipo"]

def test_global_phase():
    a, b = q(1, "x q[0];\nz q[0];\nx q[0];\nz q[0];"), q(1, "")
    assert verify_equivalence(a, b)["equivalentes"]
    assert not verify_equivalence(a, b, ignore_global_phase=False)["equivalentes"]

def test_optimization_measured():
    r = verify_optimization(q(2, "h q[1];\ncx q[0],q[1];\nh q[1];\nx q[0];\nx q[0];"), q(2, "cz q[0],q[1];"))
    assert r["valida"] and r["mejora_pct"]["puertas"] == 80.0

def test_wrong_optimization_rejected():
    assert not verify_optimization(q(2, "cx q[0],q[1];"), q(2, "cx q[1],q[0];"))["valida"]

def test_t_count():
    assert count_resources(q(1, "t q[0];\ntdg q[0];\nh q[0];"))["puertas_T"] == 2

def test_large_circuit_sampling():
    c = ghz(16)
    assert verify_equivalence(c, c.replace("h q[0];", "h q[0];\nx q[5];\nx q[5];"))["metodo"] == "muestreo"
    assert not verify_equivalence(c, c.replace("h q[0];", "h q[0];\nz q[7];"))["equivalentes"]

def test_limits():
    with pytest.raises(ValueError):
        verify_equivalence(q(23, "h q[0];"), q(23, "h q[0];"))   # no reversible: maximo 22
    with pytest.raises(ValueError):
        verify_equivalence(q(2001, ""), q(2001, ""))
    with pytest.raises(ValueError):
        verify_equivalence("not qasm", q(1, ""))


# ---- v0.3: modo reversible ----
import random
import numpy as np
from qiskit import QuantumCircuit, qasm2, transpile
from qiskit.circuit.library import CDKMRippleCarryAdder
from shogun_quantum_verifier import equivalencia, equivalencia_reversible

def _flat_adder(bits):
    add = transpile(CDKMRippleCarryAdder(bits, kind="full"), basis_gates=["x", "cx", "ccx"], optimization_level=0)
    f = QuantumCircuit(add.num_qubits); f.compose(add, inplace=True)
    return qasm2.dumps(f).split("\n")

def test_reversible_matches_exact_on_random_circuits():
    rng = random.Random(631)
    def rnd(n, m):
        qc = QuantumCircuit(n)
        for _ in range(m):
            a, b, c = rng.sample(range(n), 3)
            g = rng.choice(["x", "t", "s", "z", "cx", "cz", "swap", "ccx", "ccz", "cswap", "cp", "rz"])
            if g in ("x", "t", "s", "z"): getattr(qc, g)(a)
            elif g == "rz": qc.rz(0.7, a)
            elif g == "cp": qc.cp(0.5, a, b)
            elif g in ("cx", "cz", "swap"): getattr(qc, g)(a, b)
            else: getattr(qc, g)(a, b, c)
        return qc
    for _ in range(60):
        n = rng.randint(3, 6); a = rnd(n, rng.randint(3, 20)); b = a.copy()
        if rng.random() < 0.6:
            if rng.random() < 0.5: b.t(rng.randrange(n))
            else: b.cx(*rng.sample(range(n), 2))
        sa, sb = qasm2.dumps(a), qasm2.dumps(b)
        assert equivalencia(sa, sb)["equivalentes"] == equivalencia_reversible(sa, sb)["equivalentes"]

def test_adder_102_qubits():
    L = _flat_adder(50); base = "\n".join(L); m = len(L) // 2
    ok = verify_equivalence(base, "\n".join(L[:m] + ["x q[7];", "x q[7];", "t q[3];", "tdg q[3];"] + L[m:]))
    assert ok["equivalentes"] and ok["metodo"] == "reversible" and ok["cubits"] == 102
    assert not verify_equivalence(base, "\n".join(L[:m] + ["cx q[3],q[90];"] + L[m:]))["equivalentes"]
    r = verify_equivalence(base, "\n".join(L[:m] + ["t q[11];"] + L[m:]))
    assert not r["equivalentes"] and "fase" in r["contraejemplo"]["tipo"]

F4 = """OPENQASM 3.0;
include "stdgates.inc";
bit[2] meas;
rz(pi/2) $0;
sx $0;
rz(pi/2) $0;
rz(pi/2) $1;
sx $1;
rz(pi/2) $1;
cz $0, $1;
rz(pi/2) $1;
sx $1;
rz(pi/2) $1;
barrier $0, $1;
meas[0] = measure $0;
meas[1] = measure $1;
"""

def test_ibm_transpiled_bell_real_hardware():
    # Circuito real transpilado por IBM para ibm_kingston (F4, 6-dic-2026)
    r = verify_equivalence(F4, q(2, "h q[0];\ncx q[0],q[1];"))
    assert r["equivalentes"] and not r["iguales_exactos"]


# ---- v0.3.1: casos de la auditoría de GPT (23-dic-2026) como pruebas fijas ----
from qiskit import qasm2 as _q2
def q3(n, body): return 'OPENQASM 3.0;\ninclude "stdgates.inc";\n' + f"qubit[{n}] q;\n" + body

def _adversarial(n):
    # X en controles pares, MCX con todos los demás como control, mismos X: solo se activa con 0101...
    xs = "".join(f"x q[{i}];\n" for i in range(0, n - 2, 2))
    ctr = ",".join(f"q[{i}]" for i in range(n - 1))
    return q3(n, xs + f"ctrl({n-1}) @ x {ctr},q[{n-1}];\n" + xs)

def test_gpt_strict_global_phase_11_qubits():
    a, b = q(11, ""), q(11, "x q[0];\nz q[0];\nx q[0];\nz q[0];")
    assert not verify_equivalence(a, b, ignore_global_phase=False)["equivalentes"]
    r = verify_equivalence(a, b)
    assert r["equivalentes"] and r["certificado"]

def test_strict_global_phase_reversible_above_exhaustive():
    a, b = q(25, ""), q(25, "x q[3];\nz q[3];\nx q[3];\nz q[3];")
    assert not verify_equivalence(a, b, ignore_global_phase=False)["equivalentes"]

def test_strict_global_phase_general_sampling_with_h():
    a = q(12, "h q[0];\nh q[0];"); b = q(12, "h q[0];\nx q[0];\nz q[0];\nx q[0];\nz q[0];\nh q[0];")
    assert verify_equivalence(a, b)["metodo"] == "muestreo"
    assert not verify_equivalence(a, b, ignore_global_phase=False)["equivalentes"]

def test_gpt_rare_difference_17_qubits_is_caught_exactly():
    r = verify_equivalence(q3(17, ""), _adversarial(17))
    assert not r["equivalentes"] and r["exhaustivo"] and r["entradas_que_fallan"] == 2

def test_rare_difference_30_qubits_caught_by_targeted_inputs():
    assert not verify_equivalence(q3(30, ""), _adversarial(30))["equivalentes"]

def test_no_false_certificate_above_exhaustive():
    r = verify_equivalence(_adversarial(30), _adversarial(30))
    assert r["equivalentes"] and r["certificado"] is False and "no es una prueba" in r["estado"]
    o = verify_optimization(_adversarial(30), _adversarial(30))
    assert o["valida"] is False and o["certificada"] is False

def test_custom_gate_accepted_by_real_matrix():
    qc = QuantumCircuit(5); qc.mcx([0, 1, 2, 3], 4)        # Qiskit lo exporta como puerta propia con H dentro
    r = verify_equivalence(_q2.dumps(qc), q3(5, "ctrl(4) @ x q[0],q[1],q[2],q[3],q[4];"))
    assert r["equivalentes"] and r["certificado"]

def test_phase_counterexample_p_theta_vs_minus_theta():
    r = verify_equivalence(q(1, "p(0.7) q[0];"), q(1, "p(-0.7) q[0];"))
    assert not r["equivalentes"] and "fase" in r["contraejemplo"]["tipo"]


# ---- v0.4.0: lessons from QASMBench (public benchmark circuits) ----
def _rz_circ(n, ang, h=False):
    s = f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n'
    if h:
        s += "".join(f"h q[{i}];\n" for i in range(n))
    s += f"rz({ang!r}) q[0];\ncx q[0],q[1];\n"
    return s

def test_rounding_noise_exact_not_certified():
    r = verify_equivalence(_rz_circ(3, 0.3), _rz_circ(3, 0.3 + 2e-7))
    assert r["veredicto"] == "inconcluso" and r["equivalentes"] is None and r["certificado"] is False

def test_real_small_difference_still_caught_exact():
    r = verify_equivalence(_rz_circ(3, 0.3), _rz_circ(3, 0.31))
    assert r["equivalentes"] is False and r["certificado"] is True

def test_rounding_noise_sampling_not_certified():
    r = verify_equivalence(_rz_circ(12, 0.3, h=True), _rz_circ(12, 0.3 + 2e-7, h=True))
    assert r["metodo"] == "muestreo" and r["veredicto"] == "inconcluso" and r["certificado"] is False

def test_real_difference_caught_sampling():
    r = verify_equivalence(_rz_circ(12, 0.3, h=True), _rz_circ(12, 0.35, h=True))
    assert r["equivalentes"] is False

def test_reset_rejected():
    s = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\nreset q[0];\ncx q[0],q[1];\n'
    with pytest.raises(ValueError, match="no unitarias"):
        verify_equivalence(s, s)

def test_mid_circuit_measure_rejected():
    s = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\ncreg c[2];\nh q[0];\nmeasure q[0] -> c[0];\ncx q[0],q[1];\n'
    with pytest.raises(ValueError, match="no unitarias"):
        verify_equivalence(s, s)


# ---- v0.4.1: GPT audit of 0.4.0 (grey zone is inconclusive, never "rounding") ----
def _rz_vs_id(n, th, h=False, rev=False):
    head = f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n'
    pre = "".join(f"h q[{i}];\n" for i in range(n)) if h else ""
    pre += "cx q[0],q[1];\n"
    a = head + pre
    b = head + pre + f"rz({th!r}) q[0];\n"
    return a, b

@pytest.mark.parametrize("n,h", [(3, False), (12, True), (25, False)])
@pytest.mark.parametrize("th", [1e-5, 5e-5])
def test_intentional_small_rz_is_inconclusive_all_modes(n, h, th):
    a, b = _rz_vs_id(n, th, h)
    r = verify_equivalence(a, b)
    assert r["veredicto"] == "inconcluso" and r["equivalentes"] is None and r["certificado"] is False
    assert "advertencia" in r and "redondeo" not in r["estado"]

@pytest.mark.parametrize("n,h", [(3, False), (12, True), (25, False)])
def test_rz_above_threshold_is_distinct_all_modes(n, h):
    a, b = _rz_vs_id(n, 3e-3, h)
    r = verify_equivalence(a, b)
    assert r["veredicto"] == "distintos" and r["certificado"] is True

def _gphase(n, ph, h=False):
    head = f'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[{n}] q;\n'
    pre = "".join(f"h q[{i}];\n" for i in range(n)) if h else ""
    return head + pre, head + pre + f"gphase({ph!r});\n"

@pytest.mark.parametrize("n,h", [(3, False), (12, True), (25, False)])
def test_small_global_phase_strict_consistent_all_modes(n, h):
    a, b = _gphase(n, 5e-5, h)
    assert verify_equivalence(a, b, ignore_global_phase=False)["veredicto"] == "inconcluso"
    assert verify_equivalence(a, b)["veredicto"] in ("equivalentes", "inconcluso")
    a, b = _gphase(n, 0.01, h)
    assert verify_equivalence(a, b, ignore_global_phase=False)["veredicto"] == "distintos"

def test_tol_parameter():
    r = verify_equivalence(_rz_circ(3, 0.3), _rz_circ(3, 0.3 + 2e-7), tol=1e-6)
    assert r["veredicto"] == "equivalentes"
    with pytest.raises(ValueError):
        verify_equivalence(_rz_circ(3, 0.3), _rz_circ(3, 0.3), tol=1e-3)

def test_reset_inside_custom_gate_rejected():
    s = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nh q[0];\nreset q[0];\ncx q[0],q[1];\n'
    from qiskit import qasm3
    from qiskit import QuantumCircuit
    inner = QuantumCircuit(2); inner.h(0); inner.reset(0)
    outer = QuantumCircuit(2); outer.append(inner.to_instruction(label="mi_puerta"), [0, 1])
    from shogun_quantum_verifier import _no_unitarias
    assert "reset" in _no_unitarias(outer)
    with pytest.raises(ValueError, match="no unitarias"):
        verify_equivalence(s, s)

def test_free_parameters_rejected():
    s = 'OPENQASM 3.0;\ninclude "stdgates.inc";\ninput float theta;\nqubit[1] q;\nrz(theta) q[0];\n'
    with pytest.raises(ValueError):
        verify_equivalence(s, s)

def test_verdict_field_present():
    r = verify_equivalence(_rz_circ(3, 0.3), _rz_circ(3, 0.3))
    assert r["veredicto"] == "equivalentes"


# ---- v0.5.0: third-party circuits (PyZX benchmark files) ----
def test_ccz_in_qasm2_accepted():
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nccz q[0],q[1],q[2];\n'
    b = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nh q[2];\nccx q[0],q[1],q[2];\nh q[2];\n'
    assert verify_equivalence(a, b)["veredicto"] == "equivalentes"

def _anc_pair(n, extra=""):
    # a: CX 0->1 ; b: same plus a gate that only acts when the ancilla (last qubit) is |1>
    head = f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n'
    a = head + "cx q[0],q[1];\n"
    b = head + "cx q[0],q[1];\n" + f"cx q[{n-1}],q[0];\n" + extra
    return a, b

@pytest.mark.parametrize("n", [4, 25])
def test_ancilla_at_zero_reversible_and_exact(n):
    a, b = _anc_pair(n)
    assert verify_equivalence(a, b)["veredicto"] == "distintos"
    r = verify_equivalence(a, b, ancillas=[n - 1])
    assert r["veredicto"] in ("equivalentes", "inconcluso") and r["equivalentes"] is True
    assert r["ancillas_a_cero"] == [n - 1]
    if n <= 20:
        assert r["certificado"] is True

def test_ancilla_at_zero_sampling():
    n = 12
    head = f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n' + "".join(f"h q[{i}];\n" for i in range(n - 1))
    a, b = head, head + f"cx q[{n-1}],q[0];\n"
    assert verify_equivalence(a, b)["veredicto"] == "distintos"
    assert verify_equivalence(a, b, ancillas=[n - 1])["equivalentes"] is True

def test_ancilla_does_not_hide_real_difference():
    a, b = _anc_pair(4, "x q[2];\n")
    assert verify_equivalence(a, b, ancillas=[3])["veredicto"] == "distintos"

def test_bad_ancillas():
    a, b = _anc_pair(4)
    with pytest.raises(ValueError):
        verify_equivalence(a, b, ancillas=[9])


# ---- v0.6.0: optional second opinion (MQT QCEC) ----

try:
    import mqt.qcec  # noqa: F401
    _HAS_QCEC = True
except ImportError:
    _HAS_QCEC = False

@pytest.mark.skipif(not _HAS_QCEC, reason="mqt.qcec not installed")
def test_second_opinion_agrees_equal():
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nccz q[0],q[1],q[2];\n'
    b = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nh q[2];\nccx q[0],q[1],q[2];\nh q[2];\n'
    r = verify_equivalence(a, b, second_opinion=True)
    assert r["veredicto"] == "equivalentes" and r["contraste"] == "coinciden"
    assert r["segunda_opinion"]["herramienta"] == "mqt.qcec" and "version" in r["segunda_opinion"]

@pytest.mark.skipif(not _HAS_QCEC, reason="mqt.qcec not installed")
def test_second_opinion_agrees_distinct_with_ancillas():
    head = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[4];\n'
    a = head + "cx q[0],q[1];\n"
    b = head + "cx q[0],q[1];\ncx q[1],q[2];\n"
    r = verify_equivalence(a, b, ancillas=[3], second_opinion=True)
    assert r["veredicto"] == "distintos" and r["contraste"] == "coinciden"
    a2, b2 = head + "cx q[0],q[1];\n", head + "cx q[0],q[1];\ncx q[3],q[0];\n"
    r2 = verify_equivalence(a2, b2, ancillas=[3], second_opinion=True)
    assert r2["veredicto"] == "equivalentes" and r2["contraste"] == "coinciden"

def test_second_opinion_off_by_default():
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    assert "segunda_opinion" not in verify_equivalence(a, a)


# ---- v0.6.1: GPT audit of 0.6.0 ----
import shogun_quantum_verifier as _SQV

def _r(v): return {"veredicto": v}
@pytest.mark.parametrize("nuestro,nativo,fase_ign,esperado", [
    ("equivalentes", "equivalent", True, "coinciden"),
    ("equivalentes", "equivalent_up_to_global_phase", True, "coinciden"),
    ("equivalentes", "not_equivalent", True, "desacuerdo"),
    ("distintos", "not_equivalent", True, "coinciden"),
    ("distintos", "equivalent", True, "desacuerdo"),
    ("equivalentes", "probably_equivalent", True, "sin_contraste"),
    ("distintos", "probably_not_equivalent", True, "sin_contraste"),
    ("distintos", "equivalent_up_to_phase", True, "sin_contraste"),
    ("equivalentes", "timeout", True, "sin_contraste"),
    ("equivalentes", "no_information", True, "sin_contraste"),
    ("equivalentes", "algo_nuevo", True, "sin_contraste"),
    ("inconcluso", "equivalent", True, "sin_contraste"),
    # strict global phase: QCEC ignores global phase, only not_equivalent counts
    ("equivalentes", "equivalent", False, "sin_contraste"),
    ("distintos", "equivalent", False, "sin_contraste"),
    ("distintos", "not_equivalent", False, "coinciden"),
    ("equivalentes", "not_equivalent", False, "desacuerdo"),
])
def test_contrast_table(nuestro, nativo, fase_ign, esperado):
    assert _SQV._coincidencia(_r(nuestro), {"veredicto_nativo": nativo}, fase_ign) == esperado

def test_second_opinion_error_keeps_our_result(monkeypatch):
    def boom(*a, **k): raise RuntimeError("fallo simulado")
    monkeypatch.setattr(_SQV, "segunda_opinion_qcec", boom)
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    r = verify_equivalence(a, a, second_opinion=True)
    assert r["veredicto"] == "equivalentes" and r["contraste"] == "sin_contraste"
    assert "fallo simulado" in r["segunda_opinion"]["error"]

def test_second_opinion_not_installed(monkeypatch):
    monkeypatch.setattr(_SQV, "segunda_opinion_qcec", lambda *a, **k: {"disponible": False, "motivo": "no instalado"})
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    r = verify_equivalence(a, a, second_opinion=True)
    assert r["contraste"] == "sin_contraste" and r["segunda_opinion"]["disponible"] is False

def test_import_error_path(monkeypatch):
    import builtins
    real = builtins.__import__
    def fake(name, *a, **k):
        if name.startswith("mqt"): raise ImportError("no mqt")
        return real(name, *a, **k)
    monkeypatch.setattr(builtins, "__import__", fake)
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    assert _SQV.segunda_opinion_qcec(a, a)["disponible"] is False

@pytest.mark.skipif(not _HAS_QCEC, reason="mqt.qcec not installed")
def test_qcec_ignores_global_phase_strict_not_certified():
    a = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nh q[0];\n'
    b = a + 'gphase(0.5);\n'
    r = verify_equivalence(a, b, ignore_global_phase=False, second_opinion=True)
    assert r["veredicto"] == "distintos" and r["contraste"] == "sin_contraste"
    r2 = verify_equivalence(a, b, second_opinion=True)
    assert r2["veredicto"] == "equivalentes" and r2["contraste"] == "coinciden"

@pytest.mark.skipif(not _HAS_QCEC, reason="mqt.qcec not installed")
def test_qcec_no_comparado_different_sizes():
    a = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    b = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[3];\nh q[0];\n'
    assert _SQV.segunda_opinion_qcec(a, b)["veredicto_nativo"] == "no_comparado"


# ---- v0.7.0: qubit layout of compiled circuits (entrada / salida maps) ----
from qiskit import QuantumCircuit as _QC, transpile as _transpile
from qiskit.transpiler import CouplingMap as _CM
from shogun_quantum_verifier import aplicar_disposicion

def _logical(n=5, seed=3):
    import random
    rnd = random.Random(seed); qc = _QC(n)
    for _ in range(40):
        g = rnd.choice(["h", "t", "cx", "ccx", "s"])
        qs = rnd.sample(range(n), {"cx": 2, "ccx": 3}.get(g, 1))
        getattr(qc, g)(*qs)
    return qc

def _compiled(qc, seed=11):
    n = qc.num_qubits
    t = _transpile(qc, coupling_map=_CM.from_line(n), basis_gates=["cx", "h", "t", "tdg", "s", "sdg", "x", "rz", "sx", "swap"],
                   optimization_level=1, seed_transpiler=seed, layout_method="sabre", routing_method="sabre")
    lay = t.layout
    entrada = lay.initial_index_layout(filter_ancillas=True)
    salida = lay.final_index_layout(filter_ancillas=True)
    return t, entrada, salida

def test_layout_compiled_circuit():
    a = _logical(); b, ent, sal = _compiled(a)
    assert ent != sal or ent != list(range(5))       # the compiler really moved qubits
    assert verify_equivalence(a, b)["veredicto"] == "distintos"
    r = verify_equivalence(a, b, layout_b={"entrada": ent, "salida": sal})
    assert r["veredicto"] == "equivalentes" and r["disposicion_b"]["entrada"] == ent

def test_layout_wrong_direction_detected():
    a = _logical(); b, ent, sal = _compiled(a)
    inv = [ent.index(i) for i in range(len(ent))]
    if inv != ent:  # non-involutive layout: using the inverse map must fail
        assert verify_equivalence(a, b, layout_b={"entrada": inv, "salida": sal})["veredicto"] == "distintos"
    assert verify_equivalence(a, b, layout_b={"entrada": ent, "salida": ent if ent != sal else list(reversed(sal))})["veredicto"] == "distintos"

def test_layout_mutation_after_mapping():
    a = _logical(); b, ent, sal = _compiled(a)
    k = next(i for i, ins in enumerate(b.data) if ins.operation.name == "cx")
    m = b.copy(); del m.data[k]
    assert verify_equivalence(a, m, layout_b={"entrada": ent, "salida": sal})["veredicto"] == "distintos"

def test_layout_three_cycle_and_distinct_maps():
    a = _QC(3); a.h(0); a.cx(0, 1); a.t(2); a.ccx(0, 1, 2)
    ent, sal = [1, 2, 0], [2, 0, 1]                 # 3-cycles, entrada != salida
    # build physical b by hand: logical i lives on entrada[i]; at the end move it to salida[i]
    b = _QC(3); b.h(ent[0]); b.cx(ent[0], ent[1]); b.t(ent[2]); b.ccx(ent[0], ent[1], ent[2])
    cur = {ent[i]: i for i in range(3)}             # physical -> logical
    import itertools
    for _ in range(3):
        for i in range(3):
            p = [w for w, l in cur.items() if l == i][0]
            if p != sal[i]:
                b.swap(p, sal[i]); lp, lq = cur[p], cur[sal[i]]; cur[p], cur[sal[i]] = lq, lp
    assert verify_equivalence(a, b, layout_b={"entrada": ent, "salida": sal})["veredicto"] == "equivalentes"
    assert verify_equivalence(a, b, layout_b={"entrada": sal, "salida": ent})["veredicto"] == "distintos"

def test_layout_preserves_global_phase_with_objects():
    a = _QC(2); a.h(0); a.cx(0, 1)
    b = _QC(2); b.h(1); b.cx(1, 0); b.global_phase = 0.7
    lay = {"entrada": [1, 0], "salida": [1, 0]}
    assert verify_equivalence(a, b, layout_b=lay)["veredicto"] == "equivalentes"
    assert verify_equivalence(a, b, ignore_global_phase=False, layout_b=lay)["veredicto"] == "distintos"
    b.global_phase = 0.0
    assert verify_equivalence(a, b, ignore_global_phase=False, layout_b=lay)["veredicto"] == "equivalentes"

def test_layout_reversible_large():
    n = 25
    a = _QC(n)
    for i in range(n - 1): a.cx(i, i + 1)
    a.ccx(0, 5, 9)
    perm = list(range(1, n)) + [0]                  # rotation, non-involutive
    b = _QC(n)
    for i in range(n - 1): b.cx(perm[i], perm[i + 1])
    b.ccx(perm[0], perm[5], perm[9])
    r = verify_equivalence(a, b, layout_b={"entrada": perm, "salida": perm})
    assert r["metodo"] == "reversible" and r["equivalentes"] is True

def test_layout_bad_maps():
    a = _QC(3); b = _QC(3)
    with pytest.raises(ValueError):
        verify_equivalence(a, b, layout_b={"entrada": [0, 0, 1], "salida": [0, 1, 2]})
    with pytest.raises(ValueError):
        verify_equivalence(a, b, layout_b={"entrada": [0, 1], "salida": [0, 1]})

@pytest.mark.skipif(not _HAS_QCEC, reason="mqt.qcec not installed")
def test_layout_with_second_opinion():
    a = _logical(); b, ent, sal = _compiled(a)
    r = verify_equivalence(a, b, layout_b={"entrada": ent, "salida": sal}, second_opinion=True)
    assert r["veredicto"] == "equivalentes" and r["contraste"] == "coinciden"


# ---- v0.7.0 audit: strict maps, both keys, same dimension ----
import numpy as _np

@pytest.mark.parametrize("bad", [[0.9, 1.1, 2.9], [False, True, 2], ["0", "1", "2"], [0.0, 1.0, 2.0], "012"])
def test_layout_rejects_non_integers(bad):
    a = _QC(3); b = _QC(3)
    with pytest.raises(ValueError):
        verify_equivalence(a, b, layout_b={"entrada": bad, "salida": [0, 1, 2]})

def test_layout_accepts_numpy_integers_and_normalizes():
    a = _QC(2); a.h(0); a.cx(0, 1)
    b = _QC(2); b.h(1); b.cx(1, 0)
    r = verify_equivalence(a, b, layout_b={"entrada": _np.array([1, 0]), "salida": [_np.int64(1), _np.int32(0)]})
    assert r["veredicto"] == "equivalentes" and r["disposicion_b"] == {"entrada": [1, 0], "salida": [1, 0]}
    assert all(type(x) is int for x in r["disposicion_b"]["entrada"] + r["disposicion_b"]["salida"])

def test_layout_requires_both_keys():
    # physical identity with real output SWAP: must not be certified equal to I by assuming salida = entrada
    a = _QC(2)
    b = _QC(2)
    with pytest.raises(ValueError):
        verify_equivalence(a, b, layout_b={"entrada": [0, 1]})
    assert verify_equivalence(a, b, layout_b={"entrada": [0, 1], "salida": [1, 0]})["veredicto"] == "distintos"

def test_layout_rejects_different_dimensions():
    for n_b in (4, 12):  # exact branch and reversible branch (>10)
        a = _QC(3); a.cx(0, 1)
        b = _QC(n_b); b.cx(0, 1)
        with pytest.raises(ValueError, match="mismos cúbits"):
            verify_equivalence(a, b, layout_b={"entrada": [0, 1, 2], "salida": [0, 1, 2]})

@pytest.mark.parametrize("bad", [{0: 2, 1: 0, 2: 1}, {2, 0, 1}, _np.array([[0, 1, 2]]), _np.array([0.0, 1.0, 2.0]), (x for x in [0, 1, 2])])
def test_layout_rejects_unordered_or_ambiguous_containers(bad):
    a = _QC(3); b = _QC(3)
    with pytest.raises(ValueError):
        verify_equivalence(a, b, layout_b={"entrada": bad, "salida": [0, 1, 2]})

def test_layout_accepts_tuple():
    a = _QC(2); a.h(0); a.cx(0, 1)
    b = _QC(2); b.h(1); b.cx(1, 0)
    assert verify_equivalence(a, b, layout_b={"entrada": (1, 0), "salida": (1, 0)})["veredicto"] == "equivalentes"
