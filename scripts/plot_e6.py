#!/usr/bin/env python3
"""
plot_e6.py — Gráfica de E6 a partir de results/e6/summary.csv.

Uso (desde la raíz del repositorio, después de parse_e6.py):
    python3 scripts/plot_e6.py

Genera results/e6/e6_costo_tiempo.png con dos paneles:
  (a) todas las configuraciones: tiempo de GEMM (N = 128) contra costo;
  (b) acercamiento a la zona donde se agrupan casi todas (costo ≥ 12), con una
      etiqueta por punto ubicada para que no se encime con otras.
Las configuraciones buenas quedan abajo a la izquierda (rápidas y baratas).

Requiere matplotlib (apt install python3-matplotlib).
"""

import csv
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Mismas tintas que plot_e1.py y plot_e2.py.
SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
GRID = "#e4e3df"
# Color por número de núcleos (identidad): paleta categórica en orden fijo.
CORE_COLORS = {1: "#2a78d6", 2: "#eb6834", 4: "#1baf7a", 8: "#eda100"}
# Posiciones candidatas de la etiqueta respecto al punto (en puntos tipográficos).
CANDIDATES = [
    (7, 0, "left", "center"), (-7, 0, "right", "center"),
    (7, 9, "left", "bottom"), (7, -9, "left", "top"),
    (-7, 9, "right", "bottom"), (-7, -9, "right", "top"),
    (0, 10, "center", "bottom"), (0, -10, "center", "top"),
    (7, 18, "left", "bottom"), (7, -18, "left", "top"),
]


def style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(color=GRID, linewidth=0.8, zorder=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(TEXT_2)
    ax.tick_params(colors=TEXT_2, labelsize=9)


def budget_lines(ax):
    for budget in (16, 32):
        ax.axvline(budget, color=TEXT_2, linewidth=1, linestyle="--", zorder=1)
        ax.annotate(f"presupuesto {budget}", (budget, 1.0),
                    xycoords=("data", "axes fraction"), xytext=(-4, -4),
                    textcoords="offset points", ha="right", va="top",
                    fontsize=8, color=TEXT_2)


def place_labels(fig, ax, points):
    """Ubica cada etiqueta en la primera posición candidata que no choque con las
    ya ubicadas, con los puntos ni con el borde del panel."""
    renderer = fig.canvas.get_renderer()
    axes_box = ax.get_window_extent(renderer)
    taken = []
    for x, y, _ in points:  # los puntos también son obstáculos
        px, py = ax.transData.transform((x, y))
        taken.append(matplotlib.transforms.Bbox.from_extents(px - 6, py - 6, px + 6, py + 6))
    for budget in (16, 32):  # las líneas de presupuesto también: el texto no las cruza
        bx, _ = ax.transData.transform((budget, 0))
        taken.append(matplotlib.transforms.Bbox.from_extents(bx - 1, axes_box.y0, bx + 1, axes_box.y1))
    for x, y, text in sorted(points, key=lambda p: (-p[1], p[0])):
        chosen = None
        for dx, dy, ha, va in CANDIDATES:
            t = ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points",
                            ha=ha, va=va, fontsize=8, color=TEXT_2, zorder=4)
            box = t.get_window_extent(renderer).expanded(1.04, 1.15)
            inside = (box.x0 >= axes_box.x0 and box.x1 <= axes_box.x1
                      and box.y0 >= axes_box.y0 and box.y1 <= axes_box.y1)
            if inside and not any(box.overlaps(o) for o in taken):
                chosen = box
                break
            t.remove()
        if chosen is None:  # sin lugar libre: queda en la primera posición
            dx, dy, ha, va = CANDIDATES[0]
            t = ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points",
                            ha=ha, va=va, fontsize=8, color=TEXT_2, zorder=4)
            chosen = t.get_window_extent(renderer)
        taken.append(chosen)


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    results = os.path.join(os.path.dirname(here), "results", "e6")
    with open(os.path.join(results, "summary.csv"), newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit("ERROR: summary.csv vacío")

    data = [(float(r["cost"]), float(r["time_ms"]), int(r["cores"]),
             f"{r['cores']}n·a{r['width']}·VL{r['vl']}") for r in rows]

    fig, (ax_all, ax_zoom) = plt.subplots(
        1, 2, figsize=(11.0, 4.8), dpi=200, gridspec_kw={"width_ratios": [1, 1.5]})
    fig.patch.set_facecolor(SURFACE)

    zoom = [d for d in data if d[0] >= 12]
    y_lo = min(d[1] for d in zoom)
    y_hi = max(d[1] for d in zoom)
    pad = 0.12 * (y_hi - y_lo)

    for ax in (ax_all, ax_zoom):
        style(ax)
        budget_lines(ax)
        seen = set()
        for x, y, c, _ in data:
            ax.scatter(x, y, s=55, color=CORE_COLORS[c], edgecolor=SURFACE, linewidth=1.5,
                       zorder=3, label=None if c in seen else f"{c} núcleo{'s' if c > 1 else ''}")
            seen.add(c)
        ax.set_xlabel("Costo = núcleos × (ancho/2 + VL/128)", color=TEXT_2, fontsize=9.5)

    ax_all.set_xlim(0, 34)
    ax_all.set_ylim(0, max(d[1] for d in data) * 1.15)
    ax_all.set_ylabel("Tiempo de GEMM, N = 128 (ms)", color=TEXT_2, fontsize=10)
    ax_all.set_title("(a) Todas las configuraciones", color=TEXT, fontsize=10.5, loc="left")
    # Recuadro de la zona ampliada en el panel (b).
    ax_all.add_patch(plt.Rectangle((11, y_lo - pad), 23, (y_hi - y_lo) + 2 * pad,
                                   fill=False, edgecolor=TEXT_2, linewidth=0.8,
                                   linestyle=":", zorder=2))

    ax_zoom.set_xlim(10, 37)
    ax_zoom.set_ylim(y_lo - pad, y_hi + 2.2 * pad)
    ax_zoom.set_title("(b) Acercamiento: costo ≥ 12", color=TEXT, fontsize=10.5, loc="left")

    fig.suptitle("E6 · Tiempo de GEMM según el costo", color=TEXT, fontsize=12,
                 x=0.01, ha="left")
    handles, labels = ax_all.get_legend_handles_labels()
    order = sorted(range(len(labels)), key=lambda i: int(labels[i].split()[0]))
    fig.legend([handles[i] for i in order], [labels[i] for i in order],
               frameon=False, fontsize=9, labelcolor=TEXT, ncol=4,
               loc="upper right", bbox_to_anchor=(0.995, 0.985))
    fig.tight_layout(rect=(0, 0, 1, 0.95))

    # Etiquetas: en (a) solo las que quedan fuera del acercamiento; en (b) todas
    # las de la zona. Se ubican después de fijar ejes y tamaños.
    fig.canvas.draw()
    place_labels(fig, ax_all, [(x, y, t) for x, y, _, t in data if x < 12])
    place_labels(fig, ax_zoom, [(x, y, t) for x, y, _, t in zoom])

    out = os.path.join(results, "e6_costo_tiempo.png")
    fig.savefig(out, facecolor=SURFACE)
    print(f"Escrito: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
