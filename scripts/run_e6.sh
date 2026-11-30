#!/usr/bin/env bash
# Ejecuta E6: 10 configuraciones (núcleos × ancho × VL) con costo ≤ 32 y N = 128,
# más 1 corrida de control contra E3.
#
# Uso:   [JOBS=n] ./scripts/run_e6.sh /ruta/a/gem5/build/ARM_MESI/gem5.opt
# Salida: results/e6/c<NÚCLEOS>_w<ANCHO>_vl<VL>/  y  results/e6/control_e3/

set -euo pipefail

fail() {
    printf 'Error: %s\n' "$1" >&2
    exit 1
}

[[ $# -eq 1 ]] || { printf 'Uso: [JOBS=n] %s /ruta/a/gem5.opt\n' "$0" >&2; exit 2; }

GEM5_BIN="$(realpath "$1")"
[[ -x "$GEM5_BIN" ]] || fail "gem5.opt no existe o no es ejecutable: $GEM5_BIN"

JOBS="${JOBS:-1}"
[[ "$JOBS" =~ ^[1-9][0-9]*$ ]] || fail "JOBS debe ser un entero positivo: $JOBS"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
GEM5_ROOT="$(cd "$(dirname "$GEM5_BIN")/../.." && pwd)"

CONFIG="$REPO_ROOT/configs/run_e6.py"
SOURCE_E6="$REPO_ROOT/src/gemm_e6.c"
SOURCE_E3="$REPO_ROOT/src/gemm_sve.c"
BIN_E6="$REPO_ROOT/bin/gemm_e6"
BIN_E3="$REPO_ROOT/bin/gemm_sve"
OUTPUT_ROOT="$REPO_ROOT/results/e6"
CC="${AARCH64_CC:-aarch64-linux-gnu-gcc}"
OBJDUMP="${CC%gcc}objdump"
SIZE=128

command -v "$CC" >/dev/null 2>&1 || fail "no se encontró el compilador cruzado: $CC"
for f in "$CONFIG" "$SOURCE_E6" "$SOURCE_E3" \
         "$GEM5_ROOT/include/gem5/m5ops.h" "$GEM5_ROOT/util/m5/build/arm64/out/libm5.a"; do
    [[ -f "$f" ]] || fail "no existe: $f"
done

# Configuraciones: "núcleos ancho VL". Cada una está justificada en docs/E6.md.
# Costo = núcleos × (ancho/2 + VL/128); configs/run_e6.py rechaza las que pasan de 32.
CONFIGS=(
    "8 2 128"     # 16
    "8 2 256"     # 24
    "8 4 256"     # 32
    "4 8 512"     # 32
    "4 2 512"     # 20
    "4 4 256"     # 16
    "2 2 1024"    # 18
    "2 4 1024"    # 20
    "1 8 1024"    # 12
    "1 2 128"     #  2
)

name_of() { printf 'c%s_w%s_vl%s' "$1" "$2" "$3"; }

# Igual que E1–E4: revisar todos los destinos antes de empezar; nunca sobrescribir.
for c in "${CONFIGS[@]}"; do
    set -- $c
    [[ ! -e "$OUTPUT_ROOT/$(name_of "$1" "$2" "$3")" ]] || \
        fail "ya existe una salida: $OUTPUT_ROOT/$(name_of "$1" "$2" "$3")"
done
[[ ! -e "$OUTPUT_ROOT/control_e3" ]] || fail "ya existe una salida: $OUTPUT_ROOT/control_e3"

mkdir -p "$REPO_ROOT/bin" "$OUTPUT_ROOT"
COMMON=(-O3 -static -march=armv8-a+sve -DGEM5 -I"$GEM5_ROOT/include")
LINK=(-L"$GEM5_ROOT/util/m5/build/arm64/out" -lm5)

printf '%s\n' "Compilando gemm_e6 (SVE + OpenMP)..."
# El aviso del enlazador sobre dlopen en binarios estáticos es normal (libgomp).
rm -f "$BIN_E6"
"$CC" "${COMMON[@]}" -fopenmp "$SOURCE_E6" "${LINK[@]}" -o "$BIN_E6" 2>&1 \
    | grep -v -E "dlopen|gomp_load_plugin" || true
[[ -x "$BIN_E6" ]] || fail "no se pudo compilar $BIN_E6"

printf '%s\n' "Compilando gemm_sve de E3 (para el control)..."
"$CC" "${COMMON[@]}" "$SOURCE_E3" "${LINK[@]}" -o "$BIN_E3"

SVE_OPS=$("$OBJDUMP" -d --disassemble=gemm._omp_fn.0 "$BIN_E6" | grep -cE '\bz[0-9]+\.' || true)
printf 'Instrucciones SVE en el núcleo paralelo de gemm_e6: %s\n' "$SVE_OPS"
(( SVE_OPS > 0 )) || fail "gemm_e6 no contiene instrucciones SVE"

FAILLOG="$(mktemp)"
trap 'rm -f "$FAILLOG"' EXIT

# Una corrida. La salida de gem5 va solo a run.log; aquí se imprime una línea.
run_one() {
    local cores="$1" width="$2" vl="$3" mode="$4"
    local out tag check extra=()
    if [[ "$mode" == control ]]; then
        out="$OUTPUT_ROOT/control_e3"; tag="control E3"; check="E3_VALIDATION: PASS"
        extra=(--control)
    else
        out="$OUTPUT_ROOT/$(name_of "$cores" "$width" "$vl")"
        tag="$cores núcleos, ancho $width, VL $vl"; check="E6_VALIDATION: PASS"
    fi
    local start=$SECONDS
    mkdir -p "$out"
    if ! "$GEM5_BIN" -d "$out" "$CONFIG" --cores "$cores" --width "$width" --vl "$vl" \
            --size "$SIZE" "${extra[@]}" > "$out/run.log" 2>&1; then
        printf 'FALLÓ  %-28s gem5 terminó con error (ver %s/run.log)\n' "$tag" "$out" >&2
        printf '%s\n' "$tag" >> "$FAILLOG"; return 1
    fi
    if ! grep -q "$check" "$out/run.log"; then
        printf 'FALLÓ  %-28s la validación no dio PASS\n' "$tag" >&2
        printf '%s\n' "$tag" >> "$FAILLOG"; return 1
    fi
    printf 'OK     %-28s %4d s\n' "$tag" $((SECONDS - start))
}

printf 'Ejecutando %d configuraciones + 1 control con JOBS=%s...\n' "${#CONFIGS[@]}" "$JOBS"
for c in "${CONFIGS[@]}" "1 8 512 control"; do
    set -- $c
    run_one "$1" "$2" "$3" "${4:-e6}" &
    while (( $(jobs -rp | wc -l) >= JOBS )); do wait -n || true; done
done
wait

if [[ -s "$FAILLOG" ]]; then
    printf 'Corridas fallidas:\n' >&2
    sed 's/^/  - /' "$FAILLOG" >&2
    fail "$(wc -l < "$FAILLOG") corrida(s) fallaron"
fi
printf '%s\n' "E6 completado: resultados en $OUTPUT_ROOT"
