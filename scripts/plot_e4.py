
#!/usr/bin/env python3

import argparse
import csv

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt



ROOT = Path(__file__).resolve().parent.parent

SIZES = (64, 128)
CORES = (1, 2, 4, 8)

# Paleta visual de E2.
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"

BLUE = "#2a78d6"
ORANGE = "#eb6834"



def style(ax):

    ax.set_facecolor(SURFACE)

    ax.set_axisbelow(True)

    ax.grid(
        axis="y",
        color=GRID,
        linewidth=0.8
    )

    for spine in ("top", "right", "left"):
        ax.spines[spine].set_visible(False)

    ax.spines["bottom"].set_color(TEXT_2)

    ax.tick_params(
        axis="both",
        colors=TEXT_2,
        labelsize=9,
        length=0
    )

    ax.xaxis.label.set_color(TEXT)
    ax.yaxis.label.set_color(TEXT)
    ax.title.set_color(TEXT)



def load_results(path):

    results = {}

    with open(path, newline="") as f:

        for row in csv.DictReader(f):

            # Los controles escalares no participan
            # en las graficas de escalabilidad.
            if row["mode"] != "omp":
                continue

            n = int(row["N"])
            cores = int(row["cores"])

            key = (n, cores)

            if key in results:
                raise ValueError(
                    f"Configuracion duplicada: {key}"
                )

            results[key] = {
                "speedup": float(row["speedup"]),
                "efficiency": float(row["efficiency"]),
            }

    for n in SIZES:

        for p in CORES:

            if (n, p) not in results:
                raise ValueError(
                    f"Faltan resultados N={n}, cores={p}"
                )

    return results


def plot_results(results, output):

    fig, axes = plt.subplots(
        2,
        2,
        figsize=(10, 7),
        dpi=200,
        sharey="row"
    )

    fig.patch.set_facecolor(SURFACE)

    for col, n in enumerate(SIZES):

        speedups = [
            results[(n, p)]["speedup"]
            for p in CORES
        ]

        efficiencies = [
            results[(n, p)]["efficiency"] * 100
            for p in CORES
        ]


        ax = axes[0, col]

        style(ax)

        ax.plot(
            CORES,
            CORES,
            linestyle="--",
            color=TEXT_2,
            linewidth=1.2,
            label="Ideal"
        )

        ax.plot(
            CORES,
            speedups,
            color=BLUE,
            linewidth=2,
            marker="o",
            markersize=6,
            markeredgecolor=SURFACE,
            markeredgewidth=1.5,
            label="Medido",
            zorder=3
        )

        for p, value in zip(CORES, speedups):

            ax.annotate(
                f"{value:.2f}",
                (p, value),
                xytext=(0, 9),
                textcoords="offset points",
                ha="center",
                fontsize=9,
                color=TEXT
            )

        ax.set_title(
            f"Speedup - N = {n}",
            fontsize=12,
            fontweight="bold"
        )

        ax.set_xticks(CORES)
        ax.set_xlim(0.5, 8.5)
        ax.set_ylim(0, 9)
        ax.set_yticks(range(0, 9, 2))
        ax.set_xlabel("Nucleos")

        if col == 0:
            ax.set_ylabel("Speedup")

        ax.legend(
            frameon=False,
            fontsize=9,
            loc="upper left"
        )

        ax = axes[1, col]

        style(ax)

        bars = ax.bar(
            range(len(CORES)),
            efficiencies,
            color=BLUE,
            edgecolor=SURFACE,
            linewidth=1,
            width=0.6,
            zorder=3
        )

        ax.axhline(
            100,
            color=TEXT_2,
            linestyle="--",
            linewidth=1
        )

        ax.bar_label(
            bars,
            labels=[
                f"{value:.1f}%"
                for value in efficiencies
            ],
            padding=4,
            fontsize=9,
            color=TEXT
        )

        ax.set_title(
            f"Eficiencia - N = {n}",
            fontsize=12,
            fontweight="bold"
        )

        ax.set_xticks(
            range(len(CORES)),
            labels=CORES
        )

        ax.set_ylim(0, 115)
        ax.set_yticks(range(0, 101, 25))
        ax.set_xlabel("Nucleos")

        if col == 0:
            ax.set_ylabel("Eficiencia (%)")

    fig.suptitle(
        "E4 - Escalabilidad de GEMM OpenMP",
        fontsize=15,
        fontweight="bold",
        color=TEXT
    )

    fig.tight_layout(
        rect=(0, 0, 1, 0.95)
    )

    fig.savefig(
        output,
        facecolor=SURFACE
    )

    plt.close(fig)

    print(f"Grafica generada: {output}")


def main():

    parser = argparse.ArgumentParser(
        description="Graficas del experimento E4"
    )

    parser.add_argument(
        "--results",
        type=Path,
        default=ROOT / "results/e4"
    )

    args = parser.parse_args()

    csv_path = args.results / "summary.csv"

    output = args.results / "e4_speedup.png"

    results = load_results(csv_path)

    plot_results(results, output)

    print("E4_PLOT: PASS")


if __name__ == "__main__":
    main()
