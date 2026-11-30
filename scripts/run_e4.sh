
# Ejecuta las 8 corridas oficiales de E4 y 2 controles contra E2.
#
# Uso:
# JOBS=1 ./scripts/run_e4.sh /ruta/a/gem5.opt

set -euo pipefail

usage() {
    printf '%s\n' \
        "Uso: [JOBS=n] $0 /ruta/a/gem5.opt" >&2
}

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}


if [[ $# -ne 1 ]]; then
    usage
    exit 2
fi

GEM5_BIN="$1"

[[ -x "$GEM5_BIN" ]] || \
    fail "gem5.opt no existe o no es ejecutable: $GEM5_BIN"

GEM5_BIN="$(realpath "$GEM5_BIN")"

JOBS="${JOBS:-1}"

[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || \
    fail "JOBS debe ser un entero positivo"


SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
GEM5_ROOT="$(cd "$(dirname "$GEM5_BIN")/../.." && pwd)"

SOURCE_OMP="$REPO_ROOT/src/gemm_omp.c"
SOURCE_SCALAR="$REPO_ROOT/src/gemm_scalar.c"

CONFIG="$REPO_ROOT/configs/run_e4.py"

BENCHMARK_OMP="$REPO_ROOT/bin/gemm_omp"
BENCHMARK_SCALAR="$REPO_ROOT/bin/gemm_scalar"

M5_INCLUDE="$GEM5_ROOT/include/gem5/m5ops.h"
LIBM5="$GEM5_ROOT/util/m5/build/arm64/out/libm5.a"

OUTPUT_ROOT="$REPO_ROOT/results/e4"

CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"


command -v "$CC" >/dev/null 2>&1 || \
    fail "No se encontro el compilador: $CC"

[[ -f "$SOURCE_OMP" ]] || \
    fail "No existe $SOURCE_OMP"

[[ -f "$SOURCE_SCALAR" ]] || \
    fail "No existe $SOURCE_SCALAR"

[[ -f "$CONFIG" ]] || \
    fail "No existe $CONFIG"

[[ -f "$M5_INCLUDE" ]] || \
    fail "No se encontro gem5/m5ops.h"

[[ -f "$LIBM5" ]] || \
    fail "No se encontro libm5.a para AArch64"

# N=128 primero, siguiendo la metodologia de E2.
SIZES=(128 64)
CORES=(1 2 4 8)


for size in "${SIZES[@]}"; do

    for cores in "${CORES[@]}"; do

        output="$OUTPUT_ROOT/c${cores}_N${size}"

        [[ ! -e "$output" ]] || \
            fail "Ya existe una salida: $output"

    done

    output="$OUTPUT_ROOT/control_N${size}"

    [[ ! -e "$output" ]] || \
        fail "Ya existe una salida: $output"

done

mkdir -p "$REPO_ROOT/bin" "$OUTPUT_ROOT"


printf '%s\n' "Compilando GEMM OpenMP para AArch64..."

"$CC" -O2 -fno-tree-vectorize -march=armv8-a \
    -static -fopenmp -DGEM5 \
    -I"$GEM5_ROOT/include" \
    "$SOURCE_OMP" \
    -L"$GEM5_ROOT/util/m5/build/arm64/out" \
    -lm5 \
    -o "$BENCHMARK_OMP"

printf '%s\n' "Compilando GEMM escalar para AArch64..."

"$CC" -O2 -fno-tree-vectorize -march=armv8-a \
    -static -DGEM5 \
    -I"$GEM5_ROOT/include" \
    "$SOURCE_SCALAR" \
    -L"$GEM5_ROOT/util/m5/build/arm64/out" \
    -lm5 \
    -o "$BENCHMARK_SCALAR"


FAILLOG="$(mktemp)"

trap 'rm -f "$FAILLOG"' EXIT

record_failure() {

    local tag="$1"
    local reason="$2"

    printf 'FALLO  %-24s %s\n' "$tag" "$reason" >&2

    printf '%s: %s\n' "$tag" "$reason" >> "$FAILLOG"
}


run_one() {

    local cores="$1"
    local size="$2"
    local mode="$3"

    local output
    local tag
    local validation
    local start=$SECONDS

    local extra_args=()

    if [[ "$mode" == "control" ]]; then

        output="$OUTPUT_ROOT/control_N${size}"
        tag="control N=$size"
        validation="E1_VALIDATION: PASS"

        extra_args+=(--control)

    else

        output="$OUTPUT_ROOT/c${cores}_N${size}"
        tag="cores=$cores N=$size"
        validation="E4_VALIDATION: PASS"

    fi

    if ! mkdir "$output"; then

        record_failure "$tag" "No se pudo crear el directorio"
        return 1

    fi

    if ! "$GEM5_BIN" -d "$output" "$CONFIG" \
        --cores "$cores" \
        --size "$size" \
        --width 2 \
        "${extra_args[@]}" \
        > "$output/run.log" 2>&1; then

        record_failure "$tag" "gem5 termino con error"
        return 1

    fi

    if [[ ! -s "$output/stats.txt" || \
          ! -s "$output/config.ini" ]]; then

        record_failure "$tag" "Faltan archivos de resultados"
        return 1

    fi

    if ! grep -qF "$validation" "$output/run.log"; then

        record_failure "$tag" "La validacion no dio PASS"
        return 1

    fi

    if [[ "$mode" != "control" ]]; then

        if ! grep -qE \
            "^N=${size}[[:space:]]+hilos=${cores}[[:space:]]+C.*errores=0$" \
            "$output/run.log"; then

            record_failure "$tag" "Numero de hilos incorrecto"
            return 1

        fi

    fi

    local blocks

    blocks="$(grep -c 'Begin Simulation Statistics' \
        "$output/stats.txt" || true)"

    if [[ "$blocks" != "2" ]]; then

        record_failure "$tag" "Se esperaban 2 bloques estadisticos"
        return 1

    fi

    printf 'OK     %-24s %4d s\n' \
        "$tag" "$((SECONDS - start))"
}


launch() {

    run_one "$@" &

    while (( $(jobs -rp | wc -l) >= JOBS )); do
        wait -n || true
    done
}


printf 'Ejecutando 10 corridas con JOBS=%s...\n' "$JOBS"

for size in "${SIZES[@]}"; do

    for cores in "${CORES[@]}"; do

        launch "$cores" "$size" "normal"

    done

    launch 1 "$size" "control"

done

wait


if [[ -s "$FAILLOG" ]]; then

    printf 'Corridas fallidas:\n' >&2

    sed 's/^/  - /' "$FAILLOG" >&2

    fail "$(wc -l < "$FAILLOG") corrida(s) fallaron"

fi

printf '%s\n' \
    "E4 completado: 10 corridas generadas en $OUTPUT_ROOT"
