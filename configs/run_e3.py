"""
run_e3.py
Experimento E3: sistema de gem5 para comparar GEMM escalar contra SVE.

"""

import argparse
import os

import m5
from m5.objects import *


# ---------------- Parámetros fijos ----------------

VLS = [128, 256, 512, 1024]

FREQUENCY = "2GHz"
L1I_SIZE = "32kB"
L1D_SIZE = "32kB"
L2_SIZE = "256kB"

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BINARIES = {
    "scalar": os.path.join(PROJECT_DIR, "bin", "gemm_sve_scalar"),
    "sve": os.path.join(PROJECT_DIR, "bin", "gemm_sve"),
}


# ---------------- Cachés----------------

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


# ---------------- Argumentos ----------------

parser = argparse.ArgumentParser(description="Experimento E3 GEMM (SVE)")
parser.add_argument("--variant", required=True, choices=["scalar", "sve"])
parser.add_argument("--vl", type=int, choices=VLS, default=128)  # no afecta a scalar
parser.add_argument("--size", required=True, type=int, choices=[64, 128])
args = parser.parse_args()

BINARY = BINARIES[args.variant]

if not os.path.isfile(BINARY):
    raise SystemExit("ERROR: No existe el binario AArch64: " + BINARY)
if not os.access(BINARY, os.X_OK):
    raise SystemExit("ERROR: El binario no tiene permisos de ejecucion")


# ---------------- Núcleo ----------------

system = System()

# O3 con los valores por defecto de gem5
system.cpu = DerivO3CPU(cpu_id=0)

# Parámetro del simulador
system.cpu.forwardComSize = 64

system.clk_domain = SrcClockDomain()
system.clk_domain.clock = FREQUENCY
system.clk_domain.voltage_domain = VoltageDomain()
system.cpu.clk_domain = system.clk_domain


# ---------------- Memoria principal ----------------

system.mem_mode = "timing"
system.mem_ranges = [AddrRange("512MiB")]

system.membus = SystemXBar()

system.mem_ctrl = MemCtrl()
system.mem_ctrl.dram = DDR3_1600_8x8()
system.mem_ctrl.dram.range = system.mem_ranges[0]
system.mem_ctrl.port = system.membus.mem_side_ports

system.system_port = system.membus.cpu_side_ports


# ---------------- Jerarquía de cachés ----------------

system.l2bus = L2XBar()

system.cpu.icache = L1Cache(size=L1I_SIZE)
system.cpu.dcache = L1Cache(size=L1D_SIZE)
system.l2cache = L2Cache(size=L2_SIZE)

system.cpu.icache.cpu_side = system.cpu.icache_port
system.cpu.icache.mem_side = system.l2bus.cpu_side_ports

system.cpu.dcache.cpu_side = system.cpu.dcache_port
system.cpu.dcache.mem_side = system.l2bus.cpu_side_ports

system.l2cache.cpu_side = system.l2bus.mem_side_ports
system.l2cache.mem_side = system.membus.cpu_side_ports

system.cpu.createInterruptController()
system.cpu.connectUncachedPorts(system.membus.cpu_side_ports, system.membus.mem_side_ports)


# ---------------- Programa (modo SE) ----------------

process = Process()
process.executable = BINARY
process.cmd = [BINARY, str(args.size)]

system.workload = SEWorkload.init_compatible(BINARY)
system.cpu.workload = process
system.cpu.createThreads()

# Longitud vectorial SVE, en múltiplos de 128 bits
for isa in system.cpu.isa:
    isa.sve_vl_se = args.vl // 128


# ---------------- Simulación ----------------

root = Root(full_system=False, system=system)
m5.instantiate()

print("\n========== EXPERIMENTO E3 ==========")
print("CPU: O3, 1 nucleo,", FREQUENCY)
print("Variante:", args.variant)
print("VL (bits):", args.vl if args.variant == "sve" else "-")
print("N:", args.size)
print("Binario:", BINARY)
print("===================================\n")

exit_event = m5.simulate()
print("Simulacion finalizada:", exit_event.getCause())

m5.stats.dump()
