
"""
run_e6.py — Sistema de gem5 para E6 (diseño integrado bajo presupuesto).

Es configs/run_e4.py (mismo sistema multinúcleo: L1 privadas, L2 compartida
por L2XBar, 2 GHz, DDR3) con dos parámetros más por núcleo:
    --width  ancho de las 7 etapas del O3 (E2)
    --vl     longitud vectorial SVE en bits (E3), vía isa.sve_vl_se
y el benchmark bin/gemm_e6 (SVE de E3 + OpenMP de E4).

Costo (enunciado):  Costo = núcleos × (ancho/2 + VL/128)

Uso:
    gem5.opt -d <salida> configs/run_e6.py --cores 8 --width 2 --vl 256

Control contra E3 (1 núcleo, ancho 8, binario bin/gemm_sve de E3):
    gem5.opt -d <salida> configs/run_e6.py --cores 1 --width 8 --vl 512 --control
"""

import argparse
import os
import m5

from m5.objects import *



CORES = [1, 2, 4, 8]
WIDTHS = [1, 2, 4, 8]
VLS = [128, 256, 512, 1024]
BUDGET = 32

FREQUENCY = "2GHz"
ROB_SIZE = 192

L1I_SIZE = "32kB"
L1D_SIZE = "32kB"
L2_SIZE = "256kB"

PROJECT_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

BINARY_E6 = os.path.join(PROJECT_DIR, "bin", "gemm_e6")
BINARY_E3 = os.path.join(PROJECT_DIR, "bin", "gemm_sve")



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
    description="Experimento E6 GEMM: nucleos x ancho x VL bajo presupuesto"
)

parser.add_argument(
    "--cores",
    required=True,
    type=int,
    choices=CORES
)

parser.add_argument(
    "--size",
    type=int,
    choices=[64, 128],
    default=128
)

parser.add_argument(
    "--width",
    required=True,
    type=int,
    choices=WIDTHS
)

parser.add_argument(
    "--vl",
    required=True,
    type=int,
    choices=VLS
)

parser.add_argument(
    "--control",
    action="store_true",
    help="Correr bin/gemm_sve (E3) con 1 nucleo y ancho 8 para comparar contra E3"
)

args = parser.parse_args()

COST = args.cores * (args.width / 2 + args.vl / 128)
if COST > BUDGET and not args.control:
    parser.error(f"costo {COST:g} > presupuesto {BUDGET}")

if args.control:
    if args.cores != 1 or args.width != 8:
        parser.error("--control requiere 1 nucleo y ancho 8 (configuracion de E3)")

    BINARY = BINARY_E3
else:
    BINARY = BINARY_E6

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

    # Longitud vectorial SVE, en multiplos de 128 bits (igual que run_e3.py).
    # OJO: tiene que ir DESPUES de createThreads(). Antes de esa llamada cpu.isa
    # esta vacia (createThreads crea los objetos ArmISA), y el bucle no haria
    # nada sin avisar: todas las corridas quedarian con la VL por defecto (128).
    if len(cpu.isa) == 0:
        raise SystemExit("ERROR: el nucleo no tiene objetos ISA para fijar la VL")
    for isa in cpu.isa:
        isa.sve_vl_se = args.vl // 128


root = Root(full_system=False, system=system)

m5.instantiate()

print("\n========== EXPERIMENTO E6 ==========")
print("Arquitectura: AArch64")
print("Modo: SE")
print("CPU: o3")
print("Control E3:", args.control)
print("Ancho (fetch/decode/rename/dispatch/issue/wb/commit):",
      args.width)
print("ROB:", ROB_SIZE)
print("forwardComSize:", 64)
print("Nucleos:", args.cores)
print("VL (bits):", args.vl)
print("Costo:", COST)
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
