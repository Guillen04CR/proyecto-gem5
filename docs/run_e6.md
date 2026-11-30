# Ejecutar E6

E6 busca la mejor arquitectura para GEMM (N = 128) con un presupuesto de 32:

```
Costo = núcleos × (ancho/2 + VL/128)
```

## Qué se reutiliza

| Pieza | Viene de | Qué aporta |
|---|---|---|
| `src/gemm_e6.c` | `src/gemm_sve.c` (E3) + `src/gemm_omp.c` (E4) | Núcleo de cálculo SVE de E3 (orden i-k-j, vectorizado sobre j) con el reparto por filas, el calentamiento de hilos y la ROI de E4. El código SVE no depende de la VL: el mismo binario sirve para 128–1024 bits |
| `configs/run_e6.py` | `configs/run_e4.py` | El mismo sistema multinúcleo (L1 privadas, L2 compartida por L2XBar, 2 GHz, DDR3, ROB 192, `forwardComSize = 64`), más `--vl` (como en `run_e3.py`) y una verificación del presupuesto |
| `scripts/run_e6.sh`, `parse_e6.py`, `plot_e6.py` | Scripts de E2–E4 | Misma estructura: no sobrescribe, corridas en paralelo con `JOBS`, validación en cada `run.log` |

## Configuraciones

Todas con N = 128 y el mismo binario `bin/gemm_e6`.

| Núcleos | Ancho | VL | Costo | Qué pone a prueba |
|---|---|---|---|---|
| 1 | 2 | 128 | 2 | Núcleo mínimo: referencia de costo |
| 1 | 8 | 1024 | 12 | El núcleo más potente posible (sin paralelismo entre núcleos) |
| 2 | 2 | 1024 | 18 | Pocos núcleos con la VL máxima |
| 2 | 4 | 1024 | 20 | Ídem, con algo más de ancho |
| 4 | 4 | 256 | 16 | Equilibrio, dentro de presupuesto 16 |
| 4 | 2 | 512 | 20 | Núcleos angostos (E2) con VL media |
| 4 | 8 | 512 | 32 | Presupuesto completo en núcleos anchos |
| 8 | 2 | 128 | 16 | Muchos núcleos baratos (E4), presupuesto 16 |
| 8 | 2 | 256 | 24 | Muchos núcleos angostos con más VL |
| 8 | 4 | 256 | 32 | Presupuesto completo en muchos núcleos |

Las de costo ≤ 16 sirven para el análisis de sensibilidad con presupuesto 16.

**Protocolo de coherencia:** se usa la jerarquía clásica de E1–E4 (L2XBar
coherente, tipo MESI). Con el reparto por filas, cada hilo escribe solo sus filas
de C (alineadas a 64 bytes) y A y B solo se leen, así que no hay falso compartido;
E5 mostró que, sin falso compartido, el tráfico de coherencia es mínimo en ambos
protocolos, y que con más núcleos MESI tiene menor latencia de fallo que MOESI.

## Uso

Dentro del contenedor (`docker compose run --rm gem5`), desde la raíz del repo:

```bash
JOBS=3 ./scripts/run_e6.sh ~/arqui/gem5/build/ARM_MESI/gem5.opt
python3 scripts/parse_e6.py
python3 scripts/plot_e6.py
```

- 10 configuraciones + 1 control. El script compila `bin/gemm_e6` y
  `bin/gemm_sve` (este último con las opciones de E3, para el control).
- Se niega a sobrescribir. Para repetir, borrar antes `results/e6/`.

## Control contra E3

`control_e3` corre `bin/gemm_sve` (el benchmark de E3) con 1 núcleo, ancho 8 y
VL 512 en el sistema de E6. Es la misma configuración que la corrida SVE de E3
con VL 512, así que, si `results/e3/sve512_N128/` existe, los ciclos deben ser
**idénticos**. `parse_e6.py` lo comprueba e imprime `Control contra E3: yes`.

## Salida

```text
results/e6/c<NÚCLEOS>_w<ANCHO>_vl<VL>/   stats.txt, config.ini, run.log
results/e6/control_e3/
results/e6/summary.csv                     ordenado por tiempo
results/e6/e6_costo_tiempo.png             tiempo contra costo (2 paneles)
```

| Columna | Significado |
|---|---|
| `cost` | núcleos × (ancho/2 + VL/128) |
| `time_ms` | Tiempo de la ROI (`simTicks` del bloque 1; 1 tick = 1 ps) |
| `perf_gemm_per_ms` | 1 / `time_ms` |
| `perf_per_cost` | Rendimiento por unidad de costo |
| `speedup_vs_ref` | Respecto a la configuración más barata (1 núcleo, ancho 2, VL 128) |
| `within_budget_16` | `yes` si costo ≤ 16 |
| `l1d_miss_rate` | Fallos / accesos de L1D, sumando todos los núcleos |
| `l2bus_req_util` | Fracción del tiempo con la capa de solicitudes del L2XBar ocupada (en E4 se saturó con 4 y 8 núcleos) |
