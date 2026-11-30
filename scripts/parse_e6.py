#!/usr/bin/env python3
"""
parse_e6.py — Convierte las corridas de E6 en results/e6/summary.csv.

Uso (desde la raíz del repositorio):
    python3 scripts/parse_e6.py

Para cada carpeta results/e6/c<NÚCLEOS>_w<ANCHO>_vl<VL>/:
  1. Exige "E6_VALIDATION: PASS" en run.log y exactamente 2 bloques en stats.txt.
  2. Toma el bloque 1 (ROI): tiempo = simTicks (1 tick = 1 ps).
  3. Calcula costo, rendimiento (GEMM por ms) y rendimiento/costo.
  4. Extrae los datos para explicar los resultados: tasa de fallos de L1D (suma
     de todos los núcleos), ocupación del bus hacia la L2 compartida (E4 mostró
     que se satura) e instrucciones totales.
Además compara results/e6/control_e3 con la corrida SVE de E3 (VL 512, N = 128)
si results/e3 existe: deben dar los mismos ciclos.

Solo usa la biblioteca estándar.
"""

import csv
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_e1 import EXPECTED_BLOCKS, ROI_BLOCK, ParseError, read_blocks  # noqa: E402

BUDGET = 32
RUN_RE = re.compile(r"^c(\d+)_w(\d+)_vl(\d+)$")

FIELDS = [
    "cores", "width", "vl", "cost", "time_ms", "perf_gemm_per_ms",
    "perf_per_cost", "speedup_vs_ref", "within_budget_16",
    "l1d_miss_rate", "l2bus_req_util", "insts_total", "sim_ticks",
]


def stat(block, name, path, default=None):
    if name in block:
        return float(block[name])
    if default is not None:
        return default
    raise ParseError(f"{path}: falta la estadística {name}")


def per_core_sum(block, suffix):
    """Suma una estadística de todos los núcleos (system.cpu. o system.cpuN.)."""
    pat = re.compile(r"^system\.cpu\d*\." + re.escape(suffix) + r"$")
    vals = [float(v) for k, v in block.items() if pat.match(k)]
    return sum(vals), len(vals)


def roi_block(run_dir, check):
    path = os.path.join(run_dir, "stats.txt")
    log = os.path.join(run_dir, "run.log")
    for f in (path, log):
        if not os.path.isfile(f):
            raise ParseError(f"no existe {f}")
    with open(log, encoding="utf-8", errors="replace") as f:
        if check not in f.read():
            raise ParseError(f"{log}: no contiene '{check}'")
    blocks = read_blocks(path)
    if len(blocks) != EXPECTED_BLOCKS:
        raise ParseError(f"{path}: {len(blocks)} bloques, se esperaban {EXPECTED_BLOCKS}")
    return blocks[ROI_BLOCK - 1], path


VL_RE = re.compile(r"VL=(\d+) bits")


def check_vl(run_dir, vl):
    """El benchmark imprime la VL que vio en tiempo de ejecución; debe coincidir."""
    with open(os.path.join(run_dir, "run.log"), encoding="utf-8", errors="replace") as f:
        m = VL_RE.search(f.read())
    if not m:
        raise ParseError(f"{run_dir}/run.log: no informa la VL")
    if int(m.group(1)) != vl:
        raise ParseError(f"{run_dir}: se pidió VL {vl} pero el programa corrió con VL {m.group(1)}")


def parse_run(run_dir, cores, width, vl):
    roi, path = roi_block(run_dir, "E6_VALIDATION: PASS")
    check_vl(run_dir, vl)
    ticks = stat(roi, "simTicks", path)
    acc, n_acc = per_core_sum(roi, "dcache.demandAccesses::total")
    miss, _ = per_core_sum(roi, "dcache.demandMisses::total")
    insts, n_ins = per_core_sum(roi, "commitStats0.numInsts")
    if n_acc != cores or n_ins != cores:
        raise ParseError(f"{path}: se esperaban estadísticas de {cores} núcleos")
    occ = stat(roi, "system.l2bus.reqLayer0.occupancy", path, default=0.0)
    cost = cores * (width / 2 + vl / 128)
    time_ms = ticks / 1e9
    perf = 1.0 / time_ms
    return {
        "cores": cores, "width": width, "vl": vl,
        "cost": cost,
        "time_ms": round(time_ms, 6),
        "perf_gemm_per_ms": round(perf, 4),
        "perf_per_cost": round(perf / cost, 5),
        "speedup_vs_ref": None,
        "within_budget_16": "yes" if cost <= 16 else "no",
        "l1d_miss_rate": round(miss / acc, 5) if acc else 0.0,
        "l2bus_req_util": round(occ / ticks, 4),
        "insts_total": int(insts),
        "sim_ticks": int(ticks),
    }


def control_vs_e3(results, repo):
    """Ciclos del control contra la corrida SVE 512 de E3 (N = 128), si existe."""
    ctrl_dir = os.path.join(results, "control_e3")
    if not os.path.isdir(ctrl_dir):
        return "sin_control"
    roi, path = roi_block(ctrl_dir, "E3_VALIDATION: PASS")
    mine = stat(roi, "system.cpu.numCycles", path)
    e3_dir = os.path.join(repo, "results", "e3", "sve512_N128")
    if not os.path.isfile(os.path.join(e3_dir, "stats.txt")):
        return f"sin_e3 (control: {int(mine)} ciclos)"
    e3_roi = read_blocks(os.path.join(e3_dir, "stats.txt"))[ROI_BLOCK - 1]
    theirs = float(e3_roi["system.cpu.numCycles"])
    return f"{'yes' if mine == theirs else 'no'} ({int(mine)} vs E3 {int(theirs)})"


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(here)
    results = os.path.join(repo, "results", "e6")
    out = os.path.join(results, "summary.csv")

    rows = []
    try:
        for name in sorted(os.listdir(results)):
            m = RUN_RE.match(name)
            if m:
                c, w, v = (int(x) for x in m.groups())
                rows.append(parse_run(os.path.join(results, name), c, w, v))
        control = control_vs_e3(results, repo)
    except (ParseError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    if len(rows) < 6:
        print(f"ERROR: solo {len(rows)} configuraciones; E6 exige al menos 6", file=sys.stderr)
        return 1
    over = [r for r in rows if r["cost"] > BUDGET]
    if over:
        print(f"ERROR: configuraciones sobre el presupuesto: {over}", file=sys.stderr)
        return 1

    # Referencia: la configuración más barata medida.
    ref = min(rows, key=lambda r: (r["cost"], r["time_ms"]))
    for r in rows:
        r["speedup_vs_ref"] = round(ref["time_ms"] / r["time_ms"], 3)
    rows.sort(key=lambda r: r["time_ms"])

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"{'núcleos':>7}{'ancho':>6}{'VL':>6}{'costo':>7}{'tiempo ms':>11}"
          f"{'GEMM/ms':>9}{'rend/costo':>11}{'speedup':>9}{'L1D %':>7}{'bus L2 %':>9}")
    for r in rows:
        print(f"{r['cores']:>7}{r['width']:>6}{r['vl']:>6}{r['cost']:>7g}{r['time_ms']:>11.4f}"
              f"{r['perf_gemm_per_ms']:>9.2f}{r['perf_per_cost']:>11.4f}{r['speedup_vs_ref']:>8.2f}x"
              f"{100 * r['l1d_miss_rate']:>7.1f}{100 * r['l2bus_req_util']:>9.1f}")

    best_time = rows[0]
    best_eff = max(rows, key=lambda r: r["perf_per_cost"])
    b16 = [r for r in rows if r["cost"] <= 16]
    print(f"\nMejor tiempo (costo ≤ 32): {best_time['cores']} núcleos, ancho {best_time['width']}, "
          f"VL {best_time['vl']} (costo {best_time['cost']:g}) → {best_time['time_ms']:.4f} ms")
    print(f"Mejor rendimiento/costo:   {best_eff['cores']} núcleos, ancho {best_eff['width']}, "
          f"VL {best_eff['vl']} (costo {best_eff['cost']:g})")
    if b16:
        b = min(b16, key=lambda r: r["time_ms"])
        print(f"Mejor con presupuesto 16:  {b['cores']} núcleos, ancho {b['width']}, "
              f"VL {b['vl']} (costo {b['cost']:g}) → {b['time_ms']:.4f} ms")
    print(f"Control contra E3: {control}")
    print(f"\nEscrito: {out} ({len(rows)} configuraciones)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
