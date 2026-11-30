
/*
 * gemm_omp.c — GEMM multiprocesador para E4.
 *
 * Multiplica C = A x B mediante OpenMP.
 * Mantiene el contrato de datos de gemm_scalar.c.
 *
 * Uso: ./gemm_omp [N] [HILOS]
 * Valores por defecto: N=16, HILOS=1.
 */

#include <stdio.h>
#include <stdlib.h>
#include <omp.h>

#ifdef GEM5
#include <gem5/m5ops.h>
#else
#define m5_reset_stats(delay, period) ((void)0)
#define m5_dump_stats(delay, period)  ((void)0)
#endif

/* E4 no utiliza SVE. */
#if defined(__ARM_FEATURE_SVE)
#error "gemm_omp.c debe compilarse sin +sve"
#endif

#define IDX(i, j, n) ((i) * (n) + (j))

static void init(float *A, float *B, int n)
{
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            A[IDX(i, j, n)] = (float)((i + j) % 8);
            B[IDX(i, j, n)] = (float)((i * j) % 8);
        }
    }
}

__attribute__((noinline))
static void gemm(const float *A, const float *B,
                 float *C, int n)
{
    #pragma omp parallel for schedule(static)
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            float suma = 0.0f;

            for (int k = 0; k < n; k++) {
                suma += A[IDX(i, k, n)] *
                        B[IDX(k, j, n)];
            }

            C[IDX(i, j, n)] = suma;
        }
    }
}

static long check(const float *A, const float *B,
                  const float *C, int n)
{
    long errores = 0;

    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            long ref = 0;

            for (int k = 0; k < n; k++) {
                ref += (long)A[IDX(i, k, n)] *
                       (long)B[IDX(k, j, n)];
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

    if (hilos != 1 && hilos != 2 &&
        hilos != 4 && hilos != 8) {
        fprintf(stderr, "HILOS debe ser 1, 2, 4 u 8\n");
        return EXIT_FAILURE;
    }

    size_t bytes = sizeof(float) * (size_t)n * (size_t)n;

    float *A = malloc(bytes);
    float *B = malloc(bytes);
    float *C = malloc(bytes);

    if (!A || !B || !C) {
        fprintf(stderr, "Sin memoria\n");

        free(A);
        free(B);
        free(C);

        return EXIT_FAILURE;
    }

    init(A, B, n);

    omp_set_dynamic(0);
    omp_set_num_threads(hilos);

    int hilos_reales = 0;

    #pragma omp parallel
    {
        #pragma omp master
        {
            hilos_reales = omp_get_num_threads();
        }
    }


    if (hilos_reales != hilos) {
        fprintf(stderr,
                "Error: solicitados=%d, reales=%d\n",
                hilos, hilos_reales);

        printf("E4_VALIDATION: FAIL\n");

        free(A);
        free(B);
        free(C);

        return EXIT_FAILURE;
    }

    m5_reset_stats(0, 0);

    gemm(A, B, C, n);

    m5_dump_stats(0, 0);

    long errores = check(A, B, C, n);

    printf("N=%d  hilos=%d  C[0][1]=%.1f  errores=%ld\n",
           n, hilos_reales, C[IDX(0, 1, n)], errores);

    printf("E4_VALIDATION: %s\n",
           (errores == 0) ? "PASS" : "FAIL");

    /* Liberar memoria. */
    free(A);
    free(B);
    free(C);

    return (errores == 0) ? EXIT_SUCCESS : EXIT_FAILURE;
}
