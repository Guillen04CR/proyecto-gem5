#include <stdio.h>
#include <stdlib.h>

/* ---------------- Marcas de la ROI (m5ops) ---------------- */

/* Con -DGEM5 se usan las de gem5 */
#ifdef GEM5
#include <gem5/m5ops.h>
#else
#define m5_reset_stats(delay, period) ((void)0)
#define m5_dump_stats(delay, period)  ((void)0)
#endif

/* Posición del elemento (i, j) en una matriz guardada por filas. */
#define IDX(i, j, n) ((i) * (n) + (j))

/*Alineacion de las matrices, una linea de cache de 64B*/
#define ALIGN 64

/* ---------------- Reserva de memoria ---------------- */

/*Reserva una matriz n x n alineada a una línea de caché*/
static float *alloc_matrix(int n)
{
    void *p = NULL;
    size_t bytes = sizeof(float) * (size_t)n * (size_t)n;
    if (posix_memalign(&p, ALIGN, bytes) != 0) {
        return NULL;
    }
    return p;
}

/* ---------------- Inicialización ---------------- */

/* Llena A y B con los valores acordados */
static void init(float *A, float *B, int n)
{
    for (int i = 0; i < n; i++) {
        for (int j = 0; j < n; j++) {
            A[IDX(i, j, n)] = (float)((i + j) % 8);
            B[IDX(i, j, n)] = (float)((i * j) % 8);
        }
    }
}


/* ---------------- Multiplicación---------------- */

/*
 * Orden i-k-j: el bucle de adentro recorre filas de B y C, que son contiguas,
 * y así el compilador lo puede vectorizar con SVE.
 * Para k = 0 se asigna en vez de sumar, para no tener que poner C en cero antes.
 */
__attribute__((noinline)) static void gemm(const float *restrict A,
                                           const float *restrict B,
                                           float *restrict C, int n)
{
    for (int i = 0; i < n; i++) {
        /* primera columna de A: inicializa la fila i de C */
        const float a0 = A[IDX(i, 0, n)];
        for (int j = 0; j < n; j++) {
            C[IDX(i, j, n)] = a0 * B[IDX(0, j, n)];
        }

        /* resto de columnas: acumula sobre la fila i de C */
        for (int k = 1; k < n; k++) {
            const float a = A[IDX(i, k, n)];
            for (int j = 0; j < n; j++) {
                C[IDX(i, j, n)] += a * B[IDX(k, j, n)];
            }
        }
    }
}


/* ---------------- Validación ---------------- */

/* Recalcula C con enteros y cuenta cuántos elementos no coinciden. */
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


/* ---------------- Programa principal ---------------- */

int main(int argc, char **argv)
{
    /* Tamaño de la matriz (argumento o 16 por defecto) */
    int n = (argc > 1) ? atoi(argv[1]) : 16;
    if (n < 2) {
        fprintf(stderr, "N debe ser al menos 2\n");
        return EXIT_FAILURE;
    }

    /* Reserva de memoria */
    float *A = alloc_matrix(n);
    float *B = alloc_matrix(n);
    float *C = alloc_matrix(n);
    if (!A || !B || !C) {
        fprintf(stderr, "Sin memoria\n");
        return EXIT_FAILURE;
    }

    init(A, B, n);

    /* ROI: solo se mide la multiplicación */
    m5_reset_stats(0, 0);
    gemm(A, B, C, n);
    m5_dump_stats(0, 0);

    /* Validación (fuera de la ROI) */
    long errores = check(A, B, C, n);

    printf("N=%d  C[0][1]=%.1f  errores=%ld\n", n, C[IDX(0, 1, n)], errores);
    printf("E3_VALIDATION: %s\n", (errores == 0) ? "PASS" : "FAIL");

    free(A);
    free(B);
    free(C);
    return (errores == 0) ? EXIT_SUCCESS : EXIT_FAILURE;
}
