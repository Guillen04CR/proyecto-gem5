#!/usr/bin/env python3
"""
Archivo para generacion de graficos a partir de los resultados del E3
"""

import argparse
import csv
import os
import sys

#Lector de stats.txt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parse_e1 import ParseError, number, read_blocks, EXPECTED_BLOCKS, ROI_BLOCK  # noqa: E402


# ---------------- Corridas y estadísticas ----------------

SIZES = [64, 128]
VLS = [128, 256, 512, 1024]

#Estadísticas del bloque ROI que se leen de cada corrida
STATS = {
    "sim_ticks": "simTicks",
    "cycles": "system.cpu.numCycles",
    "insts": "system.cpu.commitStats0.numInsts",
    "ipc_gem5": "system.cpu.ipc",
    "l1d_accesses": "system.cpu.dcache.demandAccesses::total",
    "l1d_misses": "system.cpu.dcache.demandMisses::total",
    "l1d_line_misses": "system.cpu.dcache.demandMshrMisses::total",  # líneas traídas de L2
    "l2_misses": "system.l2cache.demandMisses::total",
    "fmla_scalar": "system.cpu.commitStats0.committedInstType::FloatMultAcc",
    "fmla_simd": "system.cpu.commitStats0.committedInstType::SimdFloatMultAcc",
}

#Contadores de bloqueo
OPTIONAL_STATS = {
    "lq_full": "system.cpu.rename.LQFullEvents",
    "mshr_blocked": "system.cpu.dcache.blockedCycles::no_mshrs",
    "mem_order_violations": "system.cpu.iew.memOrderViolationEvents",
}

FIELDS = [
    "variant", "vl", "lanes", "N",
    "cycles", "insts", "ipc",
    "speedup_vs_e1", "insts_reduction_vs_e1", "ipc_ratio_vs_e1",
    "speedup_vs_scalar_ikj",
    "l1d_accesses", "l1d_misses", "l1d_line_misses", "l2_misses",
    "lq_full_pct", "mshr_blocked_pct", "mem_order_violations",
    "fmla_scalar", "fmla_simd",
    "roi_time_ms", "sim_ticks", "sve_vl_se",
]


def runs():
    """(variante, VL, N) en el orden del CSV."""
    for n in SIZES:
        yield ("scalar", 0, n)
        for vl in VLS:
            yield ("sve", vl, n)


def run_name(variant, vl, n):
    return f"scalar_N{n}" if variant == "scalar" else f"sve{vl}_N{n}"


# ---------------- Lectura de archivos ----------------

def ini_value(path, section, key):
    """Valor de una clave dentro de una sección de config.ini."""
    current = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("["):
                current = line
            elif current == f"[{section}]" and line.startswith(key + "="):
                return line.split("=", 1)[1]
    raise ParseError(f"{path}: falta {key} en [{section}]")


def e1_o3(results_dir):
    """Ciclos, instrucciones e IPC de la corrida O3 de E1, por N."""
    path = os.path.join(os.path.dirname(os.path.abspath(results_dir)), "e1", "summary.csv")
    if not os.path.isfile(path):
        raise ParseError(f"no existe {path}; correr primero parse_e1.py")
    with open(path, newline="", encoding="utf-8") as f:
        return {int(r["N"]): r for r in csv.DictReader(f) if r["cpu"] == "o3"}


# ---------------- Una corrida ----------------

def parse_run(results_dir, variant, vl, n):
    d = os.path.join(results_dir, run_name(variant, vl, n))
    stats = os.path.join(d, "stats.txt")
    log = os.path.join(d, "run.log")

    # Archivos y validación
    for path in (stats, log, os.path.join(d, "config.ini")):
        if not os.path.isfile(path):
            raise ParseError(f"no existe {path}")
    with open(log, encoding="utf-8", errors="replace") as f:
        if "E3_VALIDATION: PASS" not in f.read():
            raise ParseError(f"{log}: no contiene E3_VALIDATION: PASS")

    # Bloque ROI
    blocks = read_blocks(stats)
    if len(blocks) != EXPECTED_BLOCKS:
        raise ParseError(f"{stats}: tiene {len(blocks)} bloques, se esperaban {EXPECTED_BLOCKS}")
    roi = blocks[ROI_BLOCK - 1]
    v = {key: number(roi, name, stats) for key, name in STATS.items()}
    for key, name in OPTIONAL_STATS.items():
        v[key] = number(roi, name, stats) if name in roi else 0.0

    # IPC propio contra el de gem5
    ipc = v["insts"] / v["cycles"]
    if abs(ipc - v["ipc_gem5"]) > 1e-4 * max(1.0, ipc):
        raise ParseError(f"{stats}: IPC calculado {ipc:.6f} != ipc de gem5 {v['ipc_gem5']:.6f}")

    # VL que usó gem5
    vl_se = int(ini_value(os.path.join(d, "config.ini"), "system.cpu.isa", "sve_vl_se"))
    if variant == "sve" and vl_se * 128 != vl:
        raise ParseError(f"{d}: config.ini tiene sve_vl_se={vl_se}, se esperaba {vl // 128}")

    return {
        "variant": variant,
        "vl": vl if variant == "sve" else "",
        "lanes": vl // 32 if variant == "sve" else 1,
        "N": n,
        "cycles": int(v["cycles"]),
        "insts": int(v["insts"]),
        "ipc": round(ipc, 6),
        "l1d_accesses": int(v["l1d_accesses"]),
        "l1d_misses": int(v["l1d_misses"]),
        "l1d_line_misses": int(v["l1d_line_misses"]),
        "l2_misses": int(v["l2_misses"]),
        "lq_full_pct": round(100 * v["lq_full"] / v["cycles"], 2),
        "mshr_blocked_pct": round(100 * v["mshr_blocked"] / v["cycles"], 2),
        "mem_order_violations": int(v["mem_order_violations"]),
        "fmla_scalar": int(v["fmla_scalar"]),
        "fmla_simd": int(v["fmla_simd"]),
        "roi_time_ms": round(v["sim_ticks"] / 1e9, 6),
        "sim_ticks": int(v["sim_ticks"]),
        "sve_vl_se": vl_se,
    }


# ---------------- Programa principal ----------------

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Resume las corridas de E3 en un CSV")
    ap.add_argument("--results", default=os.path.join(os.path.dirname(here), "results", "e3"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = args.out or os.path.join(args.results, "summary.csv")

    try:
        rows = [parse_run(args.results, *r) for r in runs()]
        e1 = e1_o3(args.results)
    except ParseError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    # Speedups. Misma frecuencia en todo, así que se comparan ciclos:
    # speedup_vs_e1 = insts_reduction_vs_e1 x ipc_ratio_vs_e1
    scalar = {r["N"]: r for r in rows if r["variant"] == "scalar"}
    for r in rows:
        base = e1[r["N"]]
        r["speedup_vs_e1"] = round(int(base["cycles"]) / r["cycles"], 4)
        r["insts_reduction_vs_e1"] = round(int(base["insts"]) / r["insts"], 4)
        r["ipc_ratio_vs_e1"] = round(r["ipc"] / float(base["ipc"]), 4)
        r["speedup_vs_scalar_ikj"] = round(scalar[r["N"]]["cycles"] / r["cycles"], 4)

    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    # Resumen en la terminal
    print(f"{'variante':<9}{'VL':>6}{'N':>5}{'ciclos':>11}{'insts':>11}{'IPC':>7}"
          f"{'vs E1':>8}{'insts÷':>8}{'líneas L1D':>12}{'LQ llena':>10}{'MSHR':>7}")
    for r in rows:
        print(f"{r['variant']:<9}{str(r['vl']):>6}{r['N']:>5}{r['cycles']:>11}{r['insts']:>11}"
              f"{r['ipc']:>7.2f}{r['speedup_vs_e1']:>7.2f}x{r['insts_reduction_vs_e1']:>7.2f}x"
              f"{r['l1d_line_misses']:>12}{r['lq_full_pct']:>9.0f}%{r['mshr_blocked_pct']:>6.0f}%")
    print(f"\nEscrito: {out} ({len(rows)} filas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
