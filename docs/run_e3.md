# Ejecutar E3

En este experimento se compila y se simula la GEMM vectorizada con SVE
(src/gemm_sve.c) para VL de 128, 256, 512 y 1024 bits, con N = 64 y N = 128.
Además se simula el mismo programa sin vectores para tener una referencia. En
total son 10 corridas.

Todo se corre dentro del contenedor (docker compose run --rm gem5) y desde la
carpeta raíz del repo.

## Antes de empezar

Igual que para E1, hay que tener compilados gem5 para ARM y la librería libm5:

- ~/arqui/gem5/build/ARM_MESI/gem5.opt
- ~/arqui/gem5/util/m5/build/arm64/out/libm5.a

Si no los tienen, los pasos están en docs/SETUP.md.

## Correr todo

Con estos tres comandos se compila, se simula y se generan la tabla y las
gráficas:

```bash
JOBS=3 ./scripts/run_e3.sh ~/arqui/gem5/build/ARM_MESI/gem5.opt
python3 scripts/parse_e3.py
python3 scripts/plot_e3.py
```

Algunas cosas a tomar en cuenta:

- run_e3.sh compila los dos binarios y después corre las 10 simulaciones.
- JOBS es la cantidad de simulaciones que se corren al mismo tiempo. Si no se pone,
  corre una por una. Con JOBS=3 duró unos 4 minutos.
- El script no sobrescribe resultados que ya existan. Si quieren repetir todo,
  primero tienen que borrar la carpeta results/e3.
- parse_e3.py usa los resultados de E1 (results/e1/summary.csv), entonces E1 tiene
  que estar corrido antes.

## Compilar a mano

El mismo archivo se compila de dos formas, una con SVE y otra sin vectores. Esto
es lo mismo que hace run_e3.sh:

```bash
mkdir -p bin

# Versión con SVE
aarch64-linux-gnu-gcc -O3 -static -DGEM5 -I$HOME/arqui/gem5/include \
  -march=armv8-a+sve -fopt-info-vec \
  src/gemm_sve.c -L$HOME/arqui/gem5/util/m5/build/arm64/out -lm5 -o bin/gemm_sve

# Versión escalar (mismo archivo, sin vectores)
aarch64-linux-gnu-gcc -O3 -static -DGEM5 -I$HOME/arqui/gem5/include \
  -march=armv8-a -fno-tree-vectorize \
  src/gemm_sve.c -L$HOME/arqui/gem5/util/m5/build/arm64/out -lm5 -o bin/gemm_sve_scalar
```

Qué hace cada opción:

- -march=armv8-a+sve: activa SVE para que el compilador pueda usar vectores.
- -fopt-info-vec: muestra qué bucles se vectorizaron. Debería salir el mensaje
  "loop vectorized using variable length vectors".
- -march=armv8-a -fno-tree-vectorize: compila sin SVE y sin vectorización
  automática, para la versión de referencia.
- -DGEM5 y -lm5: activan las marcas de la ROI (m5_reset_stats y m5_dump_stats).
- -static: hace falta porque gem5 corre en modo SE.

Estos binarios solo funcionan dentro de gem5, por las marcas de la ROI. Si quieren
probar el programa en QEMU, hay que compilarlo sin -DGEM5 ni -lm5. En QEMU el VL se
da en bytes (16 son 128 bits y 128 son 1024 bits):

```bash
aarch64-linux-gnu-gcc -O3 -static -march=armv8-a+sve src/gemm_sve.c -o /tmp/gemm_sve
qemu-aarch64 -cpu max,sve-default-vector-length=64 /tmp/gemm_sve 128
```

Al final tiene que salir E3_VALIDATION: PASS.

## Revisar que sí se vectorizó

Cuando se corre run_e3.sh, la salida de -fopt-info-vec y la cantidad de
instrucciones SVE quedan guardadas en results/e3/vectorization.txt. Si la versión
con SVE no tiene instrucciones SVE, el script se detiene antes de simular.

También se puede revisar a mano con el desensamblado de la función gemm:

```bash
aarch64-linux-gnu-objdump -d --disassemble=gemm bin/gemm_sve | grep -E 'whilelo|ld1w|fmla|st1w|cntw'
```

Ahí deberían aparecer instrucciones como ld1w, fmla y st1w, que son las de SVE.

## Correr una sola simulación

El archivo configs/run_e3.py recibe tres opciones: --variant (scalar o sve), --vl
(128, 256, 512 o 1024) y --size (64 o 128). Si quieren hacer una prueba, es mejor
guardarla en /tmp y no en results:

```bash
~/arqui/gem5/build/ARM_MESI/gem5.opt -d /tmp/e3_sve512_N64 \
  configs/run_e3.py --variant sve --vl 512 --size 64
grep sve_vl_se /tmp/e3_sve512_N64/config.ini
```

El último comando debería mostrar sve_vl_se=4. Ese es el parámetro con el que gem5
recibe el VL, y va en múltiplos de 128 bits (4 x 128 = 512 bits).

## Archivos que se generan

```text
bin/gemm_sve, bin/gemm_sve_scalar    binarios (no se suben al repo)
results/e3/scalar_N<N>/              stats.txt, config.ini y run.log
results/e3/sve<VL>_N<N>/             stats.txt, config.ini y run.log
results/e3/vectorization.txt         salida de -fopt-info-vec
results/e3/summary.csv               tabla con las 10 corridas
results/e3/e3_speedup.png            gráfica de speedup
results/e3/e3_insts_vs_tiempo.png    gráfica de instrucciones y ciclos
```
