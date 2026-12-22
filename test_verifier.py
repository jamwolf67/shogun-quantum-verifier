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
        verify_equivalence(q(23, ""), q(23, ""))
    with pytest.raises(ValueError):
        verify_equivalence("not qasm", q(1, ""))
