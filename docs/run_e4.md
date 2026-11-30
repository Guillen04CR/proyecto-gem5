
# Ejecutar E4

E4 evalúa GEMM multiprocesador con núcleos {1, 2, 4, 8}
× N {64, 128}: **8 corridas OpenMP y 2 controles escalares
contra E2**, para un total de 10 corridas.

## Qué cambia respecto a E2

`configs/run_e4.py` se basa en `configs/run_e2.py`,
extendiendo el sistema a múltiples núcleos O3.

- **Núcleos:** 1, 2, 4 u 8, con un hilo OpenMP por núcleo.
- **Ancho coherente:** `fetchWidth`, `decodeWidth`,
  `renameWidth`, `dispatchWidth`, `issueWidth`, `wbWidth`
  y `commitWidth` toman el valor 2 por defecto.
- **ROB:** 192 entradas por núcleo.
- **Fijo, igual que E2:** frecuencia de 2 GHz,
  L1I y L1D privadas de 32 kB (2 vías), L2 compartida
  de 256 kB (8 vías) y DDR3-1600.
- **Memoria:** 512 MiB de espacio de direcciones.
- **`forwardComSize = 64`:** se conserva el ajuste
  utilizado en E2 para evitar errores de TimeBuffer
  con anchos superescalares reducidos.
- **Interconexión:** las cachés privadas se conectan
  mediante un L2XBar a una única caché L2 compartida.
- **ISA:** ARMv8 (AArch64), modo SE, sin SVE.
- **Modelo de memoria:** cachés clásicas de gem5,
  sin utilizar Ruby en la configuración de E4.

## Benchmark

`src/gemm_omp.c` conserva el contrato de datos,
la precisión `float` y el método de validación
de `src/gemm_scalar.c`.

La multiplicación de matrices se paraleliza
mediante OpenMP:

```c
#pragma omp parallel for schedule(static)
```

Cada hilo procesa un conjunto de filas de C.
La cantidad de hilos coincide con la cantidad
de núcleos simulados.

La región de interés (ROI) incluye únicamente
la llamada a GEMM paralela, incluyendo su
sincronización OpenMP.

La inicialización de las matrices, la creación
inicial del equipo de hilos y la validación
del resultado quedan fuera de la ROI.

El benchmark recibe:

```text
gemm_omp [N] [HILOS]
```

Los valores por defecto son N=16 y HILOS=1.

## Control de calidad

Las corridas OpenMP deben finalizar con:

```text
E4_VALIDATION: PASS
```

El número de hilos reportado debe coincidir
con el número de núcleos solicitado y el
contador de errores debe ser cero.

Las corridas de control utilizan el benchmark
escalar de E1 y E2, con un núcleo O3,
ancho 2 y ROB 192.

Deben finalizar con:

```text
E1_VALIDATION: PASS
```

`parse_e4.py` comprueba que los ciclos,
ticks e instrucciones coincidan exactamente
con `results/e2/summary.csv` para la
configuración equivalente.

| N | Ciclos | simTicks | Instrucciones |
|---|---:|---:|---:|
| 64 | 1245974 | 622987000 | 1610260 |
| 128 | 11185154 | 5592577000 | 12731412 |

## Uso

Dentro del contenedor (`docker compose run --rm gem5`),
desde la raíz del repositorio:

```bash
JOBS=2 ./scripts/run_e4.sh ~/arqui/gem5/build/ARM_MESI/gem5.opt
python3 scripts/parse_e4.py
python3 scripts/plot_e4.py
```

- `JOBS` indica la cantidad de corridas simultáneas
  (por defecto 1).
- Las corridas oficiales se realizaron con `JOBS=2`,
  4 procesadores lógicos y 9.7 GiB de RAM disponibles
  para el entorno WSL.
- Cada corrida guarda la salida de gem5 en `run.log`.
- El script compila los benchmarks AArch64 antes
  de ejecutar las simulaciones.
- El script se niega a sobrescribir resultados
  existentes. Para repetir las corridas, respaldar
  primero `results/e4/` y retirar esa carpeta de
  su ubicación original.
- Las pruebas manuales deben realizarse en `/tmp`,
  no en `results/`.

Ejemplo de prueba manual:

```bash
~/arqui/gem5/build/ARM_MESI/gem5.opt \
    -d /tmp/e4_c4_N128 \
    configs/run_e4.py --cores 4 --size 128 --width 2
```

Ejemplo de control escalar:

```bash
~/arqui/gem5/build/ARM_MESI/gem5.opt \
    -d /tmp/e4_control_N128 \
    configs/run_e4.py --cores 1 --size 128 --control
```

Estos ejemplos requieren que los binarios
correspondientes ya estén compilados.

## Salida

```text
results/e4/
├─ c1_N64/
├─ c2_N64/
├─ c4_N64/
├─ c8_N64/
├─ c1_N128/
├─ c2_N128/
├─ c4_N128/
├─ c8_N128/
├─ control_N64/
├─ control_N128/
├─ summary.csv
└─ e4_speedup.png
```

Cada carpeta de simulación contiene, como
evidencia principal:

- `stats.txt`: estadísticas de gem5.
- `config.ini`: configuración efectiva del sistema.
- `run.log`: salida y validación del benchmark.

`summary.csv` contiene 10 registros más el encabezado.

`e4_speedup.png` contiene las gráficas de speedup
y eficiencia para ambos tamaños de matriz.

## Lectura de las estadísticas

Cada `stats.txt` contiene dos bloques.

El primero corresponde exclusivamente a la ROI
y es el utilizado por `parse_e4.py`.

El segundo contiene las estadísticas acumuladas
desde el reset hasta el final del programa,
incluyendo la validación.

El tiempo se obtiene a partir de `simTicks`,
considerando una frecuencia de simulación
de 10^12 ticks por segundo.

## Columnas de `summary.csv`

| Columna | Significado |
|---|---|
| `N` | Dimensión de las matrices |
| `cores` | Cantidad de núcleos simulados |
| `mode` | `omp` o `control` |
| `sim_ticks` | Ticks transcurridos durante la ROI |
| `time_ms` | Tiempo simulado en milisegundos |
| `cycles` | Máximo de ciclos entre los núcleos |
| `insts` | Total de instrucciones comprometidas |
| `speedup` | Tiempo con 1 núcleo / tiempo con p núcleos |
| `efficiency` | Speedup / cantidad de núcleos |
| `serial_fraction` | Fracción serial efectiva de Amdahl |
| `l1d_accesses` | Suma de accesos de demanda a L1D |
| `l1d_misses` | Suma de fallos de demanda de L1D |
| `l1d_miss_rate` | Fallos / accesos de L1D |
| `l2_accesses` | Accesos de demanda a L2 |
| `l2_misses` | Fallos de demanda de L2 |
| `l2_miss_rate` | Fallos / accesos de L2 |
| `l2_avg_miss_latency_ns` | Latencia promedio de fallo L2, en ns |
| `dram_read_bytes` | Bytes leídos físicamente de DRAM |
| `dram_write_bytes` | Bytes escritos físicamente en DRAM |
| `dram_read_MBps` | Ancho de banda de lectura DRAM, en MB/s |
| `dram_write_MBps` | Ancho de banda de escritura DRAM, en MB/s |
| `dram_bus_util_pct` | Utilización del bus DRAM, en porcentaje |
| `dram_avg_latency_ns` | Latencia promedio de acceso DRAM, en ns |
| `insts_min` | Mínimo de instrucciones entre núcleos |
| `insts_max` | Máximo de instrucciones entre núcleos |
| `insts_imbalance_pct` | Desbalance relativo de instrucciones, en porcentaje |
| `insts_cpu0` ... `insts_cpu7` | Instrucciones comprometidas por núcleo |
| `share_cpu0` ... `share_cpu7` | Fracción de instrucciones por núcleo |
| `same_as_e2` | `yes` si el control coincide exactamente con E2 |

Las columnas `efficiency`, `serial_fraction`,
`l1d_miss_rate`, `l2_miss_rate` y `share_cpuX`
se almacenan como fracciones, no como porcentajes.

El speedup utiliza como referencia la corrida
OpenMP de un núcleo del mismo tamaño N.

Los controles escalares no participan en el
cálculo de speedup ni eficiencia.

La fracción serial efectiva no se calcula
para un núcleo.

Las columnas correspondientes a núcleos
inexistentes se dejan vacías.

## Métricas de rendimiento

Para p núcleos:

```text
T_p (ms) = simTicks / 10^9

Speedup = T_1 / T_p

Eficiencia = Speedup / p

Fracción serial efectiva =
    (1 / Speedup - 1 / p) / (1 - 1 / p)

Desbalance (%) =
    100 * (insts_max - insts_min) / (insts / p)
```

La fracción serial efectiva incorpora las
pérdidas de escalabilidad del sistema.
No representa necesariamente la proporción
de código estrictamente secuencial.

El desbalance de instrucciones es un indicador
indirecto del balance de carga y puede incluir
instrucciones de sincronización.

## Estadísticas complementarias

Para analizar la saturación de la interconexión,
se utiliza el contador:

```text
system.l2bus.reqLayer0.occupancy
```

La utilización de la capa de solicitudes
del L2XBar se calcula como:

```text
Utilización (%) = 100 * occupancy / simTicks
```

Ambos contadores se extraen del primer bloque
de `stats.txt`.

Esta métrica se analiza en `docs/E4.md`
y no forma parte del CSV principal.

## Verificación de reproducibilidad

Para regenerar el CSV sin modificar el original:

```bash
python3 scripts/parse_e4.py \
    --out /tmp/e4_summary_check.csv

cmp results/e4/summary.csv /tmp/e4_summary_check.csv \
    && echo "E4_REPRODUCIBILITY: PASS"
```

Para verificar las validaciones matemáticas:

```bash
grep -H 'VALIDATION:' results/e4/*/run.log
```

Se esperan ocho mensajes `E4_VALIDATION: PASS`
y dos mensajes `E1_VALIDATION: PASS`.

El analizador debe finalizar con:

```text
E4_PARSE: PASS
```

El generador de gráficas debe finalizar con:

```text
E4_PLOT: PASS
```

Ver `docs/E4.md` para los resultados,
el análisis de escalabilidad y las conclusiones
del experimento.
