
set -euo pipefail

usage() {
    printf '%s\n' "Uso: [JOBS=n] $0 /ruta/a/gem5/build/<VARIANTE>/gem5.opt" >&2
}

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}


# ---------------- Argumentos y rutas ----------------

if [[ $# -ne 1 ]]; then
    usage
    exit 2
fi

GEM5_BIN="$1"
[[ -x "$GEM5_BIN" ]] || fail "gem5.opt no existe o no es ejecutable: $GEM5_BIN"

JOBS="${JOBS:-1}"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || fail "JOBS debe ser un entero positivo: $JOBS"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
GEM5_ROOT="$(cd "$(dirname "$GEM5_BIN")/../.." && pwd)"

CONFIG="$REPO_ROOT/configs/run_e3.py"
BIN_SVE="$REPO_ROOT/bin/gemm_sve"
BIN_SCALAR="$REPO_ROOT/bin/gemm_sve_scalar"
OUTPUT_ROOT="$REPO_ROOT/results/e3"
CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"
OBJDUMP="${CC%gcc}objdump"

command -v "$CC" >/dev/null 2>&1 || fail "no se encontró el compilador cruzado: $CC"
[[ -f "$REPO_ROOT/src/gemm_sve.c" ]] || fail "no existe src/gemm_sve.c"
[[ -f "$CONFIG" ]] || fail "no existe la configuración: $CONFIG"
[[ -f "$GEM5_ROOT/include/gem5/m5ops.h" ]] || fail "no se encontró gem5/m5ops.h bajo: $GEM5_ROOT"
[[ -f "$GEM5_ROOT/util/m5/build/arm64/out/libm5.a" ]] || fail "no se encontró libm5.a bajo: $GEM5_ROOT"


# ---------------- Lista de corridas ----------------

SIZES=(128 64)          # N = 128 primero: son las más largas
VLS=(128 256 512 1024)

# Cada corrida: "variante vl n"
RUNS=()
for size in "${SIZES[@]}"; do
    RUNS+=("scalar 128 $size")
    for vl in "${VLS[@]}"; do
        RUNS+=("sve $vl $size")
    done
done

# Nombre de la carpeta: scalar_N64, sve512_N128, ...
run_name() {
    if [[ "$1" == scalar ]]; then
        printf 'scalar_N%s' "$3"
    else
        printf 'sve%s_N%s' "$2" "$3"
    fi
}

# No sobrescribir corridas anteriores
for r in "${RUNS[@]}"; do
    read -r variant vl size <<< "$r"
    output="$OUTPUT_ROOT/$(run_name "$variant" "$vl" "$size")"
    [[ ! -e "$output" ]] || fail "ya existe una salida: $output"
done

mkdir -p "$REPO_ROOT/bin" "$OUTPUT_ROOT"


# ---------------- Compilación ----------------

# Mismo fuente, dos binarios: con SVE y sin vectorizar
COMMON=(-O3 -static -DGEM5 -I"$GEM5_ROOT/include")
LINK=(-L"$GEM5_ROOT/util/m5/build/arm64/out" -lm5)

printf '%s\n' "Compilando GEMM SVE y su referencia escalar..."
cd "$REPO_ROOT"   # ruta relativa del fuente en vectorization.txt
"$CC" "${COMMON[@]}" -march=armv8-a+sve -fopt-info-vec src/gemm_sve.c "${LINK[@]}" \
    -o "$BIN_SVE" 2> "$OUTPUT_ROOT/vectorization.txt"
"$CC" "${COMMON[@]}" -march=armv8-a -fno-tree-vectorize src/gemm_sve.c "${LINK[@]}" \
    -o "$BIN_SCALAR"


# ---------------- Comprobación de la vectorización ----------------

# En gemm: la versión SVE debe usar registros z y la escalar ningún registro vectorial
SVE_OPS=$("$OBJDUMP" -d --disassemble=gemm "$BIN_SVE" | grep -cE '\bz[0-9]+\.' || true)
SCALAR_OPS=$("$OBJDUMP" -d --disassemble=gemm "$BIN_SCALAR" \
    | grep -cE '\bz[0-9]+\.|\.(4s|2d|8h|16b)\b' || true)
{
    printf '\n# Desensamblado de gemm\n'
    printf 'instrucciones con registros z (SVE) en gemm_sve: %s\n' "$SVE_OPS"
    printf 'instrucciones vectoriales en gemm_sve_scalar: %s\n' "$SCALAR_OPS"
} >> "$OUTPUT_ROOT/vectorization.txt"

(( SVE_OPS > 0 )) || fail "gemm_sve no contiene instrucciones SVE"
(( SCALAR_OPS == 0 )) || fail "gemm_sve_scalar contiene instrucciones vectoriales"


# ---------------- Ejecución de una corrida ----------------

FAILLOG="$(mktemp)"     # nombres de las corridas que fallan
trap 'rm -f "$FAILLOG"' EXIT

run_one() {
    local variant="$1" vl="$2" size="$3"
    local name output start=$SECONDS
    name="$(run_name "$variant" "$vl" "$size")"
    output="$OUTPUT_ROOT/$name"

    mkdir -p "$output"
    if ! "$GEM5_BIN" -d "$output" "$CONFIG" \
            --variant "$variant" --vl "$vl" --size "$size" > "$output/run.log" 2>&1; then
        printf 'FALLÓ  %-14s gem5 terminó con error (ver %s/run.log)\n' "$name" "$output" >&2
        printf '%s\n' "$name" >> "$FAILLOG"
        return 1
    fi
    if [[ ! -f "$output/stats.txt" || ! -f "$output/config.ini" ]]; then
        printf 'FALLÓ  %-14s faltan stats.txt o config.ini\n' "$name" >&2
        printf '%s\n' "$name" >> "$FAILLOG"
        return 1
    fi
    if ! grep -q 'E3_VALIDATION: PASS' "$output/run.log"; then
        printf 'FALLÓ  %-14s la validación no dio PASS\n' "$name" >&2
        printf '%s\n' "$name" >> "$FAILLOG"
        return 1
    fi
    printf 'OK     %-14s %4d s\n' "$name" $((SECONDS - start))
}


# ---------------- Lanzamiento (JOBS en paralelo) ----------------

printf 'Ejecutando %d corridas con JOBS=%s...\n' "${#RUNS[@]}" "$JOBS"
for r in "${RUNS[@]}"; do
    read -r variant vl size <<< "$r"
    run_one "$variant" "$vl" "$size" &
    while (( $(jobs -rp | wc -l) >= JOBS )); do
        wait -n || true
    done
done
wait


# ---------------- Resumen ----------------

if [[ -s "$FAILLOG" ]]; then
    printf 'Corridas fallidas:\n' >&2
    sed 's/^/  - /' "$FAILLOG" >&2
    fail "$(wc -l < "$FAILLOG") corrida(s) fallaron; las demás quedaron en $OUTPUT_ROOT"
fi
printf 'E3 completado: %d corridas generadas en %s\n' "${#RUNS[@]}" "$OUTPUT_ROOT"
