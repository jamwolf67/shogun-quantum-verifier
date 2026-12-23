"""Run shogun-quantum-verifier over every QASMBench circuit: original vs Qiskit-optimized, plus one mutation."""
import sys, glob, json, time, signal, random
# Usage: git clone --depth 1 https://github.com/pnnl/QASMBench qb && python benchmark_qasmbench.py
import shogun_quantum_verifier as V
from qiskit import transpile, qasm2
def alarm(*a): raise TimeoutError
signal.signal(signal.SIGALRM, alarm)  # POSIX only (Linux/macOS)
out = []
files = sorted(f for f in glob.glob("qb/**/*.qasm", recursive=True) if "transpiled" not in f)
for f in files:
    r = dict(file=f.split("qb/")[1])
    try:
        signal.alarm(120)
        t = open(f).read()
        qc = V.cargar(t, 2000)
        r["q"] = qc.num_qubits; r["puertas"] = qc.size()
        rev = V._es_reversible(qc) if hasattr(V, "_es_reversible") else None
        r["reversible"] = rev
        if rev:
            basis = ["x", "cx", "ccx", "swap", "rz", "p", "t", "tdg", "s", "sdg", "z"]
        elif qc.num_qubits <= 22:
            basis = ["rz", "sx", "x", "cx"]
        else:
            r["estado"] = "fuera de alcance"; out.append(r); signal.alarm(0); continue
        opt = transpile(qc, basis_gates=basis, optimization_level=3, seed_transpiler=1)
        r["puertas_opt"] = opt.size()
        a, b = qasm2.dumps(qc), qasm2.dumps(opt)
        t0 = time.time(); res = V.verificar(a, b); r["t"] = round(time.time()-t0, 3)
        r["eq"] = res["equivalentes"]; r["cert"] = res.get("certificado"); r["metodo"] = res.get("metodo")
        r["veredicto"] = res.get("veredicto"); r["desviacion"] = res.get("desviacion_maxima")
        # mutation: remove one random two-qubit unitary gate (never barrier/delay) from the optimized circuit
        ops = [i for i, ins in enumerate(opt.data)
               if ins.operation.num_qubits >= 2 and ins.operation.name not in ("barrier", "delay")]
        if ops:
            k = random.Random(7).choice(ops)
            r["mut_puerta"] = opt.data[k].operation.name; r["mut_indice"] = k
            m = opt.copy(); del m.data[k]
            res2 = V.verificar(a, qasm2.dumps(m))
            r["mut_veredicto"] = res2.get("veredicto")
            # attributable only if the unmutated pair was not already "distintos"
            r["mut_atribuible"] = r["veredicto"] != "distintos"
            r["mut_detectada"] = res2.get("veredicto") == "distintos"
        signal.alarm(0)
    except TimeoutError:
        r["estado"] = "tiempo agotado (120 s)"
    except Exception as e:
        signal.alarm(0); r["estado"] = "error: " + type(e).__name__ + ": " + str(e)[:120]
    out.append(r); print(json.dumps(r, ensure_ascii=False), flush=True)
import subprocess, qiskit
meta = {"verifier": V.__version__, "qiskit": qiskit.__version__,
        "qasmbench_commit": subprocess.run(["git", "-C", "qb", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip(),
        "transpile": "optimization_level=3, seed_transpiler=1", "mutation_seed": 7, "timeout_s": 120}
json.dump({"meta": meta, "resultados": out}, open("benchmark_qasmbench_results.json", "w"), ensure_ascii=False, indent=1)
