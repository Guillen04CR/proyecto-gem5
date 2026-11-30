/*
 * gemm_e6.c — GEMM para E6: SVE (E3) + varios hilos con OpenMP (E4).
 *
 * Combina los dos benchmarks ya validados del proyecto, sin cambiar ninguno:
 *   - Núcleo de cálculo de src/gemm_sve.c (E3): orden i-k-j, que el compilador
 *     vectoriza con SVE sobre j (filas contiguas de B y C).
 *   - Reparto y ROI de src/gemm_omp.c (E4): filas de C repartidas entre hilos con
 *     "parallel for schedule(static)", región de calentamiento para crear los
 *     hilos FUERA de la ROI, y m5ops llamadas solo por el hilo principal.
 *
 * Contrato de datos del grupo (docs/gemm_scalar.md): A[i][j] = (i+j)%8,
 * B[i][j] = (i*j)%8, validación exacta contra referencia entera.
 *
 * El código SVE es "agnóstico a la longitud vectorial": el MISMO binario corre
 * con cualquier VL; gem5 fija la VL con isa.sve_vl_se (configs/run_e6.py).
 *
 * Uso:    ./gemm_e6 [N] [HILOS]     (N por defecto 16, HILOS 1, 2, 4 u 8)
 * Salida: E6_VALIDATION: PASS  o  E6_VALIDATION: FAIL
 */

#include <stdio.h>
#include <stdlib.h>
#include <omp.h>
#include <arm_sve.h>   /* svcntb(): bytes por registro SVE, para imprimir la VL */

#ifdef GEM5
#include <gem5/m5ops.h>
#else
#define m5_reset_stats(delay, period) ((void)0)
#define m5_dump_stats(delay, period)  ((void)0)
#endif

/* E6 SÍ usa SVE: si alguien compila sin +sve, el resultado no sería vectorial. */
#if !defined(__ARM_FEATURE_SVE)
#error "gemm_e6.c debe compilarse con -march=armv8-a+sve"
#endif

#define IDX(i, j, n) ((i) * (n) + (j))
#define ALIGN 64   /* matrices alineadas a línea de caché, igual que gemm_sve.c */

static float *alloc_matrix(int n)
{
    void *p = NULL;
    size_t bytes = sizeof(float) * (size_t)n * (size_t)n;
    if (posix_memalign(&p, ALIGN, bytes) != 0) {
        return NULL;
    }
    return p;
}

static void init(float *A, float *B, int n)
{
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            A[IDX(i, j, n)] = (float)((i + j) % 8);
            B[IDX(i, j, n)] = (float)((i * j) % 8);
        }
    }
}

/*
 * Mismo cálculo que gemm_sve.c, con el bucle i repartido entre hilos. Cada hilo
 * escribe filas completas de C, distintas de las de los otros hilos; A y B solo
 * se leen. Con N = 128 y matrices alineadas a 64 bytes, cada fila de C ocupa 8
 * líneas completas, así que dos hilos nunca escriben la misma línea.
 */
__attribute__((noinline)) static void gemm(const float *restrict A,
                                           const float *restrict B,
                                           float *restrict C, int n)
{
    #pragma omp parallel for schedule(static)
    for (int i = 0; i < n; i++) {
        const float a0 = A[IDX(i, 0, n)];
        for (int j = 0; j < n; j++) {
            C[IDX(i, j, n)] = a0 * B[IDX(0, j, n)];
        }
        for (int k = 1; k < n; k++) {
            const float a = A[IDX(i, k, n)];
            for (int j = 0; j < n; j++) {
                C[IDX(i, j, n)] += a * B[IDX(k, j, n)];
            }
        }
    }
}

static long check(const float *A, const float *B, const float *C, int n)
{
    long errores = 0;
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            long ref = 0;
            for (int k = 0; k < n; k++) {
                ref += (long)A[IDX(i, k, n)] * (long)B[IDX(k, j, n)];
            }
            if (C[IDX(i, j, n)] != (float)ref) {
                errores++;
            }
        }
    }
    return errores;
}

int main(int argc, char **argv)
{
    int n = (argc > 1) ? atoi(argv[1]) : 16;
    int hilos = (argc > 2) ? atoi(argv[2]) : 1;

    if (n < 2) {
        fprintf(stderr, "N debe ser al menos 2\n");
        return EXIT_FAILURE;
    }
    if (hilos != 1 && hilos != 2 && hilos != 4 && hilos != 8) {
        fprintf(stderr, "HILOS debe ser 1, 2, 4 u 8\n");
        return EXIT_FAILURE;
    }

    float *A = alloc_matrix(n);
    float *B = alloc_matrix(n);
    float *C = alloc_matrix(n);
    if (!A || !B || !C) {
        fprintf(stderr, "Sin memoria\n");
        free(A); free(B); free(C);
        return EXIT_FAILURE;
    }

    init(A, B, n);                                  /* fuera de la ROI */

    omp_set_dynamic(0);
    omp_set_num_threads(hilos);

    /* Calentamiento: libgomp crea los hilos en la PRIMERA región paralela.
     * Se hace aquí para que la creación de hilos quede fuera de la ROI. */
    int hilos_reales = 0;
    #pragma omp parallel
    {
        #pragma omp master
        {
            hilos_reales = omp_get_num_threads();
        }
    }
    if (hilos_reales != hilos) {
        fprintf(stderr, "Error: solicitados=%d, reales=%d\n", hilos, hilos_reales);
        printf("E6_VALIDATION: FAIL\n");
        free(A); free(B); free(C);
        return EXIT_FAILURE;
    }

    m5_reset_stats(0, 0);                           /* inicio de la ROI */
    gemm(A, B, C, n);                               /* lo único que se mide */
    m5_dump_stats(0, 0);                            /* fin de la ROI */

    long errores = check(A, B, C, n);               /* fuera de la ROI */

    printf("N=%d  hilos=%d  VL=%d bits  C[0][1]=%.1f  errores=%ld\n",
           n, hilos_reales, (int)(svcntb() * 8),
           C[IDX(0, 1, n)], errores);
    printf("E6_VALIDATION: %s\n", (errores == 0) ? "PASS" : "FAIL");

    free(A); free(B); free(C);
    return (errores == 0) ? EXIT_SUCCESS : EXIT_FAILURE;
}
