
"""

Configuracion:
    ARMv8-A, O3, 2 GHz, ancho 2, ROB 192.
    L1I y L1D privadas por nucleo.
    L2 compartida.
    GEMM paralelo mediante OpenMP.

Uso:
    gem5.opt -d <salida> configs/run_e4.py --cores 4 --size 128

Control contra E2:
    gem5.opt -d <salida> configs/run_e4.py --cores 1 --size 128 --control
"""

import argparse
import os
import m5

from m5.objects import *



CORES = [1, 2, 4, 8]
WIDTHS = [1, 2, 4, 8]

FREQUENCY = "2GHz"
ROB_SIZE = 192

L1I_SIZE = "32kB"
L1D_SIZE = "32kB"
L2_SIZE = "256kB"

PROJECT_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

BINARY_OMP = os.path.join(PROJECT_DIR, "bin", "gemm_omp")
BINARY_SCALAR = os.path.join(PROJECT_DIR, "bin", "gemm_scalar")



class L1Cache(Cache):
    assoc = 2
    tag_latency = 2
    data_latency = 2
    response_latency = 2
    mshrs = 4
    tgts_per_mshr = 20


class L2Cache(Cache):
    assoc = 8
    tag_latency = 10
    data_latency = 10
    response_latency = 10
    mshrs = 16
    tgts_per_mshr = 20


parser = argparse.ArgumentParser(
    description="Experimento E4 GEMM multiprocesador"
)

parser.add_argument(
    "--cores",
    required=True,
    type=int,
    choices=CORES
)

parser.add_argument(
    "--size",
    required=True,
    type=int,
    choices=[64, 128]
)

parser.add_argument(
    "--width",
    type=int,
    choices=WIDTHS,
    default=2
)

parser.add_argument(
    "--control",
    action="store_true",
    help="Ejecutar GEMM escalar para comparar contra E2"
)

args = parser.parse_args()


if args.control:
    if args.cores != 1 or args.width != 2:
        parser.error("--control requiere 1 nucleo y ancho 2")

    BINARY = BINARY_SCALAR
else:
    BINARY = BINARY_OMP

if not os.path.isfile(BINARY):
    raise SystemExit(
        "ERROR: No existe el binario AArch64: " + BINARY
    )

if not os.access(BINARY, os.X_OK):
    raise SystemExit(
        "ERROR: El binario no tiene permisos de ejecucion"
    )



system = System()

# Crear los nucleos O3.
system.cpu = [
    DerivO3CPU(cpu_id=i)
    for i in range(args.cores)
]

# Frecuencia fija, igual que E2.
system.clk_domain = SrcClockDomain()
system.clk_domain.clock = FREQUENCY
system.clk_domain.voltage_domain = VoltageDomain()

# Configuracion individual de cada nucleo.
for cpu in system.cpu:

    cpu.fetchWidth = args.width
    cpu.decodeWidth = args.width
    cpu.renameWidth = args.width
    cpu.dispatchWidth = args.width
    cpu.issueWidth = args.width
    cpu.wbWidth = args.width
    cpu.commitWidth = args.width

    # Evitar TimeBuffer out-of-bounds con ancho reducido.
    cpu.forwardComSize = 64

    cpu.numROBEntries = ROB_SIZE
    cpu.clk_domain = system.clk_domain


system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]

system.membus = SystemXBar()

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

system.system_port = system.membus.cpu_side_ports


# Bus y cache L2 compartidos.
system.l2bus = L2XBar()
system.l2cache = L2Cache(size=L2_SIZE)

# Cada nucleo posee sus propias caches L1I y L1D.
for cpu in system.cpu:

    cpu.icache = L1Cache(size=L1I_SIZE)
    cpu.dcache = L1Cache(size=L1D_SIZE)

    cpu.icache.cpu_side = cpu.icache_port
    cpu.icache.mem_side = system.l2bus.cpu_side_ports

    cpu.dcache.cpu_side = cpu.dcache_port
    cpu.dcache.mem_side = system.l2bus.cpu_side_ports

    cpu.createInterruptController()

    cpu.connectUncachedPorts(
        system.membus.cpu_side_ports,
        system.membus.mem_side_ports
    )

# Conectar la L2 compartida.
system.l2cache.cpu_side = system.l2bus.mem_side_ports
system.l2cache.mem_side = system.membus.cpu_side_ports



# Un solo proceso compartido por todos los nucleos.
process = Process()
process.executable = BINARY

if args.control:
    process.cmd = [BINARY, str(args.size)]
else:
    process.cmd = [
        BINARY,
        str(args.size),
        str(args.cores)
    ]

system.workload = SEWorkload.init_compatible(BINARY)

for cpu in system.cpu:
    cpu.workload = process
    cpu.createThreads()


root = Root(full_system=False, system=system)

m5.instantiate()

print("\n========== EXPERIMENTO E4 ==========")
print("Arquitectura: AArch64")
print("Modo: SE")
print("CPU: o3")
print("Control E2:", args.control)
print("Ancho (fetch/decode/rename/dispatch/issue/wb/commit):",
      args.width)
print("ROB:", ROB_SIZE)
print("forwardComSize:", 64)
print("Nucleos:", args.cores)
print("Hilos solicitados:", args.cores)
print("N:", args.size)
print("Frecuencia:", FREQUENCY)
print("L1I privada:", L1I_SIZE)
print("L1D privada:", L1D_SIZE)
print("L2 compartida:", L2_SIZE)
print("Binario:", BINARY)
print("===================================\n")

exit_event = m5.simulate()

print("Simulacion finalizada:", exit_event.getCause())

m5.stats.dump()
