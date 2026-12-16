import concurrent.futures
import json
import pathlib
import re
import subprocess
import sys

SCRATCH = pathlib.Path(r"C:\Users\andrp\.gemini\antigravity\brain\dc1d6bb0-7ea1-4b94-9d74-34e6bcef247f\scratch")
sys.path.insert(0, str(SCRATCH))
import gen_models as gen_v2

VERIFYTA = r"C:\Program Files\UPPAAL-5.0.0\app\bin\verifyta.exe"
OUT = gen_v2.OUT


def run_one_query(tag, xml_path, idx, formula, extra_args=("-T", "-u")):
    q_file = SCRATCH / f"q_{tag}_{idx}.q"
    q_file.write_text(formula + "\n", encoding="utf-8")
    cmd = [VERIFYTA, *extra_args, str(xml_path), str(q_file)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = proc.stdout + "\n" + proc.stderr
    sat = "Formula is satisfied." in out
    not_sat = "Formula is NOT satisfied." in out
    m_st = re.search(r"States stored\s*:\s*(\d+)", out)
    m_ex = re.search(r"States explored\s*:\s*(\d+)", out)
    m_ut = re.search(r"CPU user time used\s*:\s*(\d+)", out)
    m_vm = re.search(r"Virtual memory used\s*:\s*(\d+)", out)
    m_rm = re.search(r"Resident memory used\s*:\s*(\d+)", out)
    res = {
        "tag": tag,
        "idx": idx,
        "formula": formula,
        "result": "SAT" if sat else ("UNSAT" if not_sat else f"ERR({proc.returncode})"),
        "stored": int(m_st.group(1)) if m_st else None,
        "explored": int(m_ex.group(1)) if m_ex else None,
        "utime_ms": int(m_ut.group(1)) if m_ut else None,
        "vmem_kib": int(m_vm.group(1)) if m_vm else None,
        "rmem_kib": int(m_rm.group(1)) if m_rm else None,
    }
    print(f"[{tag} Q{idx:02d}] {res['result']} | stored={res['stored']} | explored={res['explored']} | "
          f"utime={res['utime_ms']}ms | rmem={res['rmem_kib']}KiB", flush=True)
    return res


def main():
    for old in OUT.glob("*.xml"):
        old.unlink()
    mission_xml = OUT / "LabSamples_Mission.xml"
    ce_xml = OUT / "LabSamples_Counterexample.xml"
    gen_v2.write(mission_xml, True, nboxes=2)
    gen_v2.write(ce_xml, False, nboxes=2)

    # Also build NBOXES=3 models in SCRATCH for scalability & non-trivial 3-box FIFO check
    n3_full_xml = SCRATCH / "LabSamples_N3_full.xml"
    gen_v2.write(n3_full_xml, True, nboxes=3)

    # NBOXES=3 reduced-batch (MAX_BATCH=2, CATALOG_SIZE=2: {60, 26}) for exhaustive 3-box FIFO & deadlock proof
    n3_txt = n3_full_xml.read_text(encoding="utf-8")
    n3_fifo_txt = (
        n3_txt
        .replace("const int CATALOG_SIZE = 10;", "const int CATALOG_SIZE = 2;")
        .replace("const int MAX_BATCH = 4;", "const int MAX_BATCH = 2;")
        .replace("const int CATALOG_BARCODE[CATALOG_SIZE] = {101, 102, 103, 104, 105, 106, 107, 108, 109, 110};",
                 "const int CATALOG_BARCODE[CATALOG_SIZE] = {101, 108};")
        .replace("const int CATALOG_TTL[CATALOG_SIZE]     = { 60,  60,  90,  90, 120, 120,  28,  26,  24,  22};",
                 "const int CATALOG_TTL[CATALOG_SIZE]     = { 60,  26};")
    )
    n3_fifo_xml = SCRATCH / "LabSamples_N3_fifo.xml"
    n3_fifo_xml.write_text(n3_fifo_txt, encoding="utf-8")

    queries = gen_v2.make_queries(2)
    tasks = []
    for idx, (f, _c) in enumerate(queries, 1):
        tasks.append(("mission", mission_xml, idx, f, ("-T", "-u")))

    # Counterexample queries
    tasks.append(("ce_notrace", ce_xml, 2, "A[] forall (i : box_id_t) not SampleBox(i).expired", ("-T", "-u")))
    tasks.append(("ce_shortest", ce_xml, 201, "A[] forall (i : box_id_t) not SampleBox(i).expired", ("-t", "1", "-u")))
    tasks.append(("ce_deadlock", ce_xml, 11, "A[] not deadlock", ("-T", "-u")))

    # NBOXES=3 scalability & capacity threshold queries
    tasks.append(("n3_full_req01a", n3_full_xml, 1, "A[] forall (i : box_id_t) not Obs_REQ01(i).ERROR", ("-o", "1", "-T", "-u")))
    tasks.append(("n3_full_req01b", n3_full_xml, 2, "A[] forall (i : box_id_t) not SampleBox(i).expired", ("-o", "1", "-T", "-u")))
    tasks.append(("n3_fifo_order", n3_fifo_xml, 12,
                  "A[] forall (i : box_id_t) forall (j : box_id_t) (((TrackSystem.BUSY_ROBOT or TrackSystem.BUSY_HUMAN) and active_box == i) imply not older_arrival[j][i])",
                  ("-T", "-u")))
    tasks.append(("n3_fifo_deadlock", n3_fifo_xml, 11, "A[] not deadlock", ("-T", "-u")))
    tasks.append(("n3_fifo_req01a", n3_fifo_xml, 1, "A[] forall (i : box_id_t) not Obs_REQ01(i).ERROR", ("-T", "-u")))

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(run_one_query, *t) for t in tasks]
        for fut in futs:
            results.append(fut.result())

    (SCRATCH / "metrics.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("ALL BENCHMARKS SAVED TO metrics.json", flush=True)


if __name__ == "__main__":
    main()
