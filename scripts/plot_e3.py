#!/usr/bin/env python3
"""
plot_e3.py
gráficas a partir de resultados
"""

import argparse
import csv
import os
import sys

import matplotlib
matplotlib.use("Agg")  # sin ventana: guarda directo a PNG
import matplotlib.pyplot as plt


# ---------------- Datos y estilo ----------------

VLS = [128, 256, 512, 1024]
SIZES = [64, 128]

COLOR = {64: "#2a78d6", 128: "#eb6834"}   # un color por N
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"
REF = "#8a8984"                           # línea de referencia

Y_TICKS = [1, 2, 4, 8, 16, 32]


def load(path):
    """Filas SVE del CSV, indexadas por (VL, N)."""
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["variant"] == "sve"]
    if len(rows) != len(VLS) * len(SIZES):
        sys.exit(f"ERROR: {path} no tiene las {len(VLS) * len(SIZES)} filas SVE esperadas")
    return {(int(r["vl"]), int(r["N"])): r for r in rows}


def style(ax, title, ylabel):
    """Ejes en escala log2, rejilla suave y leyenda arriba a la derecha."""
    ax.set_facecolor(SURFACE)
    ax.set_xscale("log", base=2)
    ax.set_xticks(VLS)
    ax.set_xticklabels([str(v) for v in VLS], color=TEXT, fontsize=10)
    ax.set_xlabel("Longitud vectorial VL (bits)", color=TEXT_2, fontsize=10)
    ax.set_yscale("log", base=2)
    ax.set_yticks(Y_TICKS)
    ax.set_yticklabels([f"{t}×" for t in Y_TICKS])
    ax.set_ylabel(ylabel, color=TEXT_2, fontsize=10)
    ax.set_title(title, color=TEXT, fontsize=12, loc="left", pad=28)
    ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(TEXT_2)
    ax.tick_params(axis="y", colors=TEXT_2, labelsize=9, length=0)
    ax.tick_params(axis="x", length=0)
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, ncol=3,
              loc="lower right", bbox_to_anchor=(1.0, 1.0), borderaxespad=0.2)


def save(fig, out):
    fig.tight_layout()
    fig.savefig(out, facecolor=SURFACE)
    plt.close(fig)
    print(f"Escrito: {out}")


# ---------------- Gráfica 1: speedup ----------------

def plot_speedup(data, out):
    fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=200)
    fig.patch.set_facecolor(SURFACE)

    # Referencia: floats que caben en un vector
    ax.plot(VLS, [v / 32 for v in VLS], linestyle="--", linewidth=1.5, color=REF,
            label="Floats por vector", zorder=2)

    for n in SIZES:
        ys = [float(data[(vl, n)]["speedup_vs_e1"]) for vl in VLS]
        ax.plot(VLS, ys, marker="o", markersize=6, linewidth=2, color=COLOR[n],
                label=f"N = {n}", zorder=3)
        ax.annotate(f"{ys[-1]:.1f}×", (VLS[-1], ys[-1]), xytext=(7, 0),
                    textcoords="offset points", va="center", fontsize=8.5, color=TEXT_2)

    style(ax, "E3 · Speedup de SVE contra el escalar de E1 (O3, ROI)",
          "Speedup (ciclos escalar / ciclos SVE)")
    save(fig, out)


# ---------------- Gráfica 2: instrucciones contra tiempo ----------------

def plot_insts_vs_time(data, out):
    fig, ax = plt.subplots(figsize=(7.2, 4.4), dpi=200)
    fig.patch.set_facecolor(SURFACE)

    for n in SIZES:
        insts = [float(data[(vl, n)]["insts_reduction_vs_e1"]) for vl in VLS]
        cycles = [float(data[(vl, n)]["speedup_vs_e1"]) for vl in VLS]
        ax.plot(VLS, insts, marker="o", markersize=6, linewidth=2, color=COLOR[n],
                label=f"Instrucciones, N = {n}", zorder=3)
        ax.plot(VLS, cycles, marker="s", markersize=6, linewidth=2, linestyle=":",
                color=COLOR[n], label=f"Ciclos, N = {n}", zorder=3)

    style(ax, "E3 · Instrucciones y ciclos: escalar de E1 ÷ SVE", "Escalar E1 ÷ SVE")
    # Leyenda dentro del gráfico, en la esquina vacía (abajo a la derecha)
    ax.legend(frameon=False, fontsize=9, labelcolor=TEXT, ncol=2, loc="lower right")
    save(fig, out)


# ---------------- Programa principal ----------------

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="Gráficas de E3")
    ap.add_argument("--results", default=os.path.join(os.path.dirname(here), "results", "e3"))
    args = ap.parse_args()

    data = load(os.path.join(args.results, "summary.csv"))
    plot_speedup(data, os.path.join(args.results, "e3_speedup.png"))
    plot_insts_vs_time(data, os.path.join(args.results, "e3_insts_vs_tiempo.png"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
