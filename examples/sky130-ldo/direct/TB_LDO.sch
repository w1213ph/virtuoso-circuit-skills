v {xschem version=3.4.4 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {SKY130 LDO nominal testbench} 45 24 0 0 0.48 0.48 {}
T {0.600 V reference and DC current load} 45 69 0 0 0.24 0.24 {}
T {Transient fixtures use the same saved LDO core} 45 104 0 0 0.24 0.24 {}
T {VIN 1.8 V    Load 10 uA    COUT 22 nF    ESR 0.1 ohm} 45 552 0 0 0.24 0.24 {}
C {LDO.sym} 450 315 0 0 {name=XDUT}
C {devices/vsource.sym} 620 182 0 0 {name=VSUP value=1.8}
N 620 212 620 235 {lab=0}
C {devices/gnd.sym} 620 235 0 0 {name=G_VSUP lab=0}
N 620 152 620 130 {lab=VIN}
N 620 130 450 130 {lab=VIN}
N 450 130 450 230 {lab=VIN}
C {LDO_NET.sym} 450 204 0 1 {name=L1 lab=VIN display=VIN}
C {devices/vsource.sym} 158 375 0 0 {name=VREF_SRC value=.6}
N 158 405 158 428 {lab=0}
C {devices/gnd.sym} 158 428 0 0 {name=G_VREF_SRC lab=0}
N 158 345 158 315 {lab=VREF}
N 158 315 325 315 {lab=VREF}
C {devices/isource.sym} 720 405 0 0 {name=ILOAD value=10u}
N 720 435 720 458 {lab=0}
C {devices/gnd.sym} 720 458 0 0 {name=G_ILOAD lab=0}
N 720 375 720 315 {lab=VOUT}
N 450 400 450 460 {lab=0}
C {devices/gnd.sym} 450 460 0 0 {name=G_DUT lab=0}
N 575 315 720 315 {lab=VOUT}
N 720 315 875 315 {lab=VOUT}
N 875 315 875 337 {lab=VOUT}
C {devices/res.sym} 875 367 0 0 {name=RESR value=0.1}
N 875 397 875 421 {lab=CLOAD}
C {devices/capa.sym} 875 451 0 0 {name=CEXT value=22n}
N 875 481 875 502 {lab=0}
C {devices/gnd.sym} 875 502 0 0 {name=G_CAP lab=0}
C {LDO_NET.sym} 215 315 0 0 {name=L2 lab=VREF display=VREF}
C {LDO_NET.sym} 656 315 0 1 {name=L3 lab=VOUT display=VOUT}
C {LDO_NET.sym} 875 410 0 1 {name=L4 lab=CLOAD display=CLOAD}
