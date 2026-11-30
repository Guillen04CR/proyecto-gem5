
#!/usr/bin/env python3

import argparse
import csv
import math
import os
import re
import sys

from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from parse_e1 import (
    EXPECTED_BLOCKS,
    ROI_BLOCK,
    ParseError,
    number,
    read_blocks,
)


ROOT = Path(__file__).resolve().parent.parent

SIZES = (64, 128)
CORES = (1, 2, 4, 8)

TICKS_PER_SECOND = 10**12

FIELDS = [
    "N",
    "cores",
    "mode",
    "sim_ticks",
    "time_ms",
    "cycles",
    "insts",
    "speedup",
    "efficiency",
    "serial_fraction",
    "l1d_accesses",
    "l1d_misses",
    "l1d_miss_rate",
    "l2_accesses",
    "l2_misses",
    "l2_miss_rate",
    "l2_avg_miss_latency_ns",
    "dram_read_bytes",
    "dram_write_bytes",
    "dram_read_MBps",
    "dram_write_MBps",
    "dram_bus_util_pct",
    "dram_avg_latency_ns",
    "insts_min",
    "insts_max",
    "insts_imbalance_pct",
    "same_as_e2",
] + [
    f"insts_cpu{i}" for i in range(8)
] + [
    f"share_cpu{i}" for i in range(8)
]


def require(condition, message):
    if not condition:
        raise ParseError(message)


def ratio(numerator, denominator):
    if denominator == 0:
        return None

    return numerator / denominator


def count(roi, key, path):
    value = number(roi, key, path)

    require(
        math.isfinite(value)
        and value >= 0
        and value == int(value),
        f"{path}: contador invalido: {key}"
    )

    return int(value)


def cpu_prefixes(roi, cores, path):

    prefixes = []

    for key in roi:
        match = re.fullmatch(
            r"(system\.cpu\d*)\.commitStats0\.numInsts",
            key
        )

        if match:
            prefixes.append(match.group(1))

    prefixes.sort(
        key=lambda p: int(p.removeprefix("system.cpu") or 0)
    )

    expected = (
        ["system.cpu"]
        if cores == 1
        else [f"system.cpu{i}" for i in range(cores)]
    )

    require(
        prefixes == expected,
        f"{path}: CPUs incorrectas: {prefixes}"
    )

    return prefixes


def load_e2(path):

    reference = {}

    with open(path, newline="") as f:

        for row in csv.DictReader(f):

            if int(row["width"]) != 2:
                continue

            if int(row["rob"]) != 192:
                continue

            n = int(row["N"])

            reference[n] = {
                "cycles": int(row["cycles"]),
                "sim_ticks": int(row["sim_ticks"]),
                "insts": int(row["insts"]),
            }

    require(
        all(n in reference for n in SIZES),
        "Faltan referencias E2 para N=64 o N=128"
    )

    return reference


def parse_run(directory, n, cores, control=False):

    stats_path = directory / "stats.txt"
    log_path = directory / "run.log"
    config_path = directory / "config.ini"

    for path in (stats_path, log_path, config_path):
        require(path.is_file(), f"No existe {path}")

    log = log_path.read_text()

    validation = (
        "E1_VALIDATION: PASS"
        if control
        else "E4_VALIDATION: PASS"
    )

    require(
        validation in log.splitlines(),
        f"{directory}: validacion incorrecta"
    )

    if not control:

        require(
            re.search(
                rf"^N={n}\s+hilos={cores}\s+C.*errores=0$",
                log,
                re.MULTILINE
            ) is not None,
            f"{directory}: numero de hilos incorrecto"
        )

    # Usar exclusivamente el bloque correspondiente a la ROI.
    blocks = read_blocks(str(stats_path))

    require(
        len(blocks) == EXPECTED_BLOCKS,
        f"{stats_path}: numero incorrecto de bloques"
    )

    roi = blocks[ROI_BLOCK - 1]

    path = str(stats_path)

    ticks = count(roi, "simTicks", path)

    require(ticks > 0, f"{path}: simTicks invalido")

    prefixes = cpu_prefixes(roi, cores, path)


    cycles = [
        count(roi, f"{p}.numCycles", path)
        for p in prefixes
    ]

    instructions = [
        count(roi, f"{p}.commitStats0.numInsts", path)
        for p in prefixes
    ]

    require(
        all(v > 0 for v in cycles + instructions),
        f"{path}: CPU sin actividad"
    )

    total_insts = sum(instructions)


    l1d_accesses = sum(
        count(roi, f"{p}.dcache.demandAccesses::total", path)
        for p in prefixes
    )

    l1d_misses = sum(
        count(roi, f"{p}.dcache.demandMisses::total", path)
        for p in prefixes
    )


    l2_accesses = count(
        roi,
        "system.l2cache.demandAccesses::total",
        path
    )

    l2_misses = count(
        roi,
        "system.l2cache.demandMisses::total",
        path
    )

    l2_latency_ticks = (
        count(
            roi,
            "system.l2cache.demandMissLatency::total",
            path
        ) / l2_misses
        if l2_misses > 0
        else None
    )

    require(
        l1d_misses <= l1d_accesses
        and l2_misses <= l2_accesses,
        f"{path}: estadisticas de cache inconsistentes"
    )

    dram = "system.mem_ctrl.dram"

    dram_read = count(
        roi, f"{dram}.dramBytesRead", path
    )

    dram_write = count(
        roi, f"{dram}.dramBytesWritten", path
    )

    dram_bus_util = number(
        roi, f"{dram}.busUtil", path
    )

    dram_latency = (
        number(roi, f"{dram}.avgMemAccLat", path) / 1000
        if dram_read > 0
        else None
    )

    time_seconds = ticks / TICKS_PER_SECOND


    row = {
        "N": n,
        "cores": cores,
        "mode": "control" if control else "omp",
        "sim_ticks": ticks,
        "time_ms": time_seconds * 1000,
        "cycles": max(cycles),
        "insts": total_insts,

        "speedup": None,
        "efficiency": None,
        "serial_fraction": None,

        "l1d_accesses": l1d_accesses,
        "l1d_misses": l1d_misses,
        "l1d_miss_rate": ratio(
            l1d_misses, l1d_accesses
        ),

        "l2_accesses": l2_accesses,
        "l2_misses": l2_misses,
        "l2_miss_rate": ratio(
            l2_misses, l2_accesses
        ),

        "l2_avg_miss_latency_ns": (
            l2_latency_ticks / 1000
            if l2_latency_ticks is not None
            else None
        ),

        "dram_read_bytes": dram_read,
        "dram_write_bytes": dram_write,

        "dram_read_MBps": (
            dram_read / time_seconds / 10**6
        ),

        "dram_write_MBps": (
            dram_write / time_seconds / 10**6
        ),

        "dram_bus_util_pct": dram_bus_util,
        "dram_avg_latency_ns": dram_latency,

        "insts_min": min(instructions),
        "insts_max": max(instructions),

        "insts_imbalance_pct": (
            (max(instructions) - min(instructions))
            / (total_insts / cores) * 100
        ),

        "same_as_e2": None,
    }

    for i in range(8):

        row[f"insts_cpu{i}"] = (
            instructions[i] if i < cores else None
        )

        row[f"share_cpu{i}"] = (
            instructions[i] / total_insts
            if i < cores else None
        )

    return row



def calculate_scaling(rows):

    for n in SIZES:

        baseline = next(
            r for r in rows
            if r["N"] == n
            and r["cores"] == 1
            and r["mode"] == "omp"
        )

        for row in rows:

            if row["N"] != n or row["mode"] != "omp":
                continue

            p = row["cores"]

            speedup = (
                baseline["sim_ticks"] / row["sim_ticks"]
            )

            row["speedup"] = speedup
            row["efficiency"] = speedup / p

            if p > 1:

                row["serial_fraction"] = (
                    (1 / speedup - 1 / p)
                    / (1 - 1 / p)
                )


def print_table(rows):

    print()
    print(
        f"{'N':>4} {'CPU':>4} {'Tiempo(ms)':>12} "
        f"{'Speedup':>9} {'Efic.(%)':>9} "
        f"{'Fs(%)':>9} {'L1D(%)':>9} {'L2(%)':>9}"
    )

    print("-" * 82)

    for r in rows:

        if r["mode"] != "omp":
            continue

        fs = r["serial_fraction"]

        fs_text = (
            f"{fs * 100:.3f}"
            if fs is not None
            else "-"
        )

        print(
            f"{r['N']:4d} "
            f"{r['cores']:4d} "
            f"{r['time_ms']:12.6f} "
            f"{r['speedup']:9.4f} "
            f"{r['efficiency'] * 100:9.3f} "
            f"{fs_text:>9} "
            f"{r['l1d_miss_rate'] * 100:9.3f} "
            f"{r['l2_miss_rate'] * 100:9.3f}"
        )

    print()
    print("Controles contra E2:")

    for r in rows:

        if r["mode"] == "control":

            print(
                f"N={r['N']} | "
                f"cycles={r['cycles']} | "
                f"insts={r['insts']} | "
                f"same_as_e2={r['same_as_e2']}"
            )



def main():

    parser = argparse.ArgumentParser(
        description="Analizador de resultados E4"
    )

    parser.add_argument(
        "--results",
        type=Path,
        default=ROOT / "results/e4"
    )

    parser.add_argument(
        "--e2",
        type=Path,
        default=ROOT / "results/e2/summary.csv"
    )

    parser.add_argument(
        "--out",
        type=Path,
        default=None
    )

    args = parser.parse_args()

    output = (
        args.out
        if args.out is not None
        else args.results / "summary.csv"
    )

    try:

        reference = load_e2(args.e2)

        rows = []

        for n in SIZES:

            for p in CORES:

                directory = (
                    args.results / f"c{p}_N{n}"
                )

                rows.append(
                    parse_run(directory, n, p)
                )

            control = parse_run(
                args.results / f"control_N{n}",
                n,
                1,
                control=True
            )

            matches = all(
                control[key] == reference[n][key]
                for key in ("cycles", "sim_ticks", "insts")
            )

            control["same_as_e2"] = (
                "yes" if matches else "no"
            )

            rows.append(control)

        calculate_scaling(rows)

        print_table(rows)

        require(
            all(
                r["same_as_e2"] == "yes"
                for r in rows
                if r["mode"] == "control"
            ),
            "Los controles no coinciden con E2"
        )

        output.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        with open(output, "w", newline="") as f:

            writer = csv.DictWriter(
                f,
                fieldnames=FIELDS,
                lineterminator="\n"
            )

            writer.writeheader()
            writer.writerows(rows)

        print()
        print(f"CSV generado: {output}")
        print("E4_PARSE: PASS")

        return 0

    except (ParseError, OSError, ValueError, KeyError) as e:

        print(f"ERROR: {e}", file=sys.stderr)

        return 1


if __name__ == "__main__":
    sys.exit(main())
