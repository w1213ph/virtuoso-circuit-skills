v {xschem version=3.4.4 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {ADC sample driver} 80 11 0 0 0.44 0.44 {}
T {Bias reference} 80 48 0 0 0.27 0.27 {}
C {ADRV_PMOS.sym} 155 140 0 0 {name=XPREF w=2 l=0.5 ad=0.6 pd=4.6 mult=1}
C {ADRV_NMOS.sym} 155 264 0 0 {name=XNREF w=1.2 l=1 ad=0.36 pd=3 mult=1}
N 155 100 155 82 {lab=VDD}
C {devices/lab_pin.sym} 155 82 0 1 {name=L1 lab=VDD}
N 155 304 155 330 {lab=VSS}
C {devices/lab_pin.sym} 155 330 0 1 {name=L2 lab=VSS}
N 185 140 220 140 {lab=VDD}
C {devices/lab_pin.sym} 220 140 0 1 {name=L3 lab=VDD}
N 185 264 220 264 {lab=VSS}
C {devices/lab_pin.sym} 220 264 0 1 {name=L4 lab=VSS}
N 155 180 155 202 {lab=VB}
N 155 202 155 224 {lab=VB}
N 115 140 91 140 {lab=VB}
N 91 140 91 202 {lab=VB}
N 91 202 155 202 {lab=VB}
N 91 202 91 264 {lab=VB}
N 91 264 115 264 {lab=VB}
N 155 202 217 202 {lab=VB}
C {devices/lab_pin.sym} 217 202 0 1 {name=L5 lab=VB}
T {Input level shift} 310 340 0 0 0.27 0.27 {}
T {Matched networks on INP and INM} 310 368 0 0 0.19 0.19 {}
C {devices/ipin.sym} 90 434 0 0 {name=P_INP lab=INP}
C {LDO_POLY.sym} 240 434 0 0 {name=XRIP w=0.35 l=66.89 mult=1}
N 240 459 240 469 {lab=VSS}
C {devices/lab_pin.sym} 240 469 0 0 {name=L6 lab=VSS}
C {LDO_MIM.sym} 240 379 0 0 {name=XCFP w=9.325 l=9.325 mf=1 m=1}
N 90 434 145 434 {lab=INP}
N 145 434 210 434 {lab=INP}
N 145 434 145 379 {lab=INP}
N 145 379 210 379 {lab=INP}
N 270 379 300 379 {lab=GINP}
N 300 379 300 434 {lab=GINP}
N 270 434 300 434 {lab=GINP}
N 300 434 410 434 {lab=GINP}
N 410 434 445 434 {lab=GINP}
C {devices/lab_pin.sym} 445 434 0 1 {name=L7 lab=GINP}
C {LDO_POLY.sym} 325 482 0 0 {name=XRUP w=0.35 l=109.795 mult=1}
C {LDO_POLY.sym} 325 552 0 1 {name=XRDP w=0.35 l=109.795 mult=1}
N 295 482 268 482 {lab=VDD}
C {devices/lab_pin.sym} 268 482 0 0 {name=L8 lab=VDD}
N 295 552 268 552 {lab=VSS}
C {devices/lab_pin.sym} 268 552 0 0 {name=L9 lab=VSS}
N 355 482 410 482 {lab=GINP}
N 355 552 410 552 {lab=GINP}
N 410 434 410 482 {lab=GINP}
N 410 482 410 552 {lab=GINP}
C {devices/lab_pin.sym} 325 507 0 1 {name=L10 lab=VSS}
C {devices/lab_pin.sym} 325 577 0 1 {name=L11 lab=VSS}
C {devices/ipin.sym} 90 650 0 0 {name=P_INM lab=INM}
C {LDO_POLY.sym} 240 650 0 0 {name=XRIN w=0.35 l=66.89 mult=1}
N 240 675 240 685 {lab=VSS}
C {devices/lab_pin.sym} 240 685 0 0 {name=L12 lab=VSS}
C {LDO_MIM.sym} 240 595 0 0 {name=XCFN w=9.325 l=9.325 mf=1 m=1}
N 90 650 145 650 {lab=INM}
N 145 650 210 650 {lab=INM}
N 145 650 145 595 {lab=INM}
N 145 595 210 595 {lab=INM}
N 270 595 300 595 {lab=GINM}
N 300 595 300 650 {lab=GINM}
N 270 650 300 650 {lab=GINM}
N 300 650 410 650 {lab=GINM}
N 410 650 445 650 {lab=GINM}
C {devices/lab_pin.sym} 445 650 0 1 {name=L13 lab=GINM}
C {LDO_POLY.sym} 325 698 0 0 {name=XRUN w=0.35 l=109.795 mult=1}
C {LDO_POLY.sym} 325 768 0 1 {name=XRDN w=0.35 l=109.795 mult=1}
N 295 698 268 698 {lab=VDD}
C {devices/lab_pin.sym} 268 698 0 0 {name=L14 lab=VDD}
N 295 768 268 768 {lab=VSS}
C {devices/lab_pin.sym} 268 768 0 0 {name=L15 lab=VSS}
N 355 698 410 698 {lab=GINM}
N 355 768 410 768 {lab=GINM}
N 410 650 410 698 {lab=GINM}
N 410 698 410 768 {lab=GINM}
C {devices/lab_pin.sym} 325 723 0 1 {name=L16 lab=VSS}
C {devices/lab_pin.sym} 325 793 0 1 {name=L17 lab=VSS}
T {Input pair and load} 572 53 0 0 0.27 0.27 {}
T {Compensated output stage} 1070 53 0 0 0.27 0.27 {}
C {ADRV_PMOS.sym} 605 195 0 1 {name=XLA w=1.875 l=1 ad=0.5625 pd=4.35 mult=28}
C {ADRV_PMOS.sym} 870 195 0 0 {name=XLB w=1.865 l=1 ad=0.5595 pd=4.33 mult=28}
C {ADRV_NMOS.sym} 605 408 0 0 {name=XIM w=6 l=1 ad=1.7999999999999998 pd=12.6 mult=5}
C {ADRV_NMOS.sym} 870 408 0 1 {name=XIP w=6 l=1 ad=1.7999999999999998 pd=12.6 mult=5}
C {ADRV_NMOS.sym} 740 560 0 0 {name=XTAIL w=8 l=1 ad=2.4 pd=16.6 mult=3}
C {ADRV_PMOS.sym} 1150 207 0 0 {name=XPO w=4 l=0.5 ad=1.2 pd=8.6 mult=6}
C {ADRV_NMOS.sym} 1150 460 0 0 {name=XNO w=6 l=1 ad=1.7999999999999998 pd=12.6 mult=4}
C {devices/iopin.sym} 740 98 3 0 {name=P_VDD lab=VDD}
C {devices/iopin.sym} 740 672 1 0 {name=P_VSS lab=VSS}
N 605 122 605 155 {lab=VDD}
N 870 122 870 155 {lab=VDD}
N 1150 122 1150 167 {lab=VDD}
N 605 122 740 122 {lab=VDD}
N 740 122 870 122 {lab=VDD}
N 870 122 1150 122 {lab=VDD}
N 740 98 740 122 {lab=VDD}
N 575 195 545 195 {lab=VDD}
C {devices/lab_pin.sym} 545 195 0 0 {name=L18 lab=VDD}
N 900 195 930 195 {lab=VDD}
C {devices/lab_pin.sym} 930 195 0 1 {name=L19 lab=VDD}
N 1180 207 1210 207 {lab=VDD}
C {devices/lab_pin.sym} 1210 207 0 1 {name=L20 lab=VDD}
N 635 408 661 408 {lab=VSS}
C {devices/lab_pin.sym} 661 408 0 1 {name=L21 lab=VSS}
N 840 408 812 408 {lab=VSS}
C {devices/lab_pin.sym} 812 408 0 0 {name=L22 lab=VSS}
N 770 560 799 560 {lab=VSS}
C {devices/lab_pin.sym} 799 560 0 1 {name=L23 lab=VSS}
N 1180 460 1210 460 {lab=VSS}
C {devices/lab_pin.sym} 1210 460 0 1 {name=L24 lab=VSS}
N 565 408 524 408 {lab=GINM}
C {devices/lab_pin.sym} 524 408 0 0 {name=L25 lab=GINM}
N 910 408 950 408 {lab=GINP}
C {devices/lab_pin.sym} 950 408 0 1 {name=L26 lab=GINP}
N 700 560 661 560 {lab=VB}
C {devices/lab_pin.sym} 661 560 0 0 {name=L27 lab=VB}
N 1110 460 1071 460 {lab=VB}
C {devices/lab_pin.sym} 1071 460 0 0 {name=L28 lab=VB}
N 736 195 736 285 {lab=VX}
N 645 195 736 195 {lab=VX}
N 736 195 830 195 {lab=VX}
N 605 235 605 285 {lab=VX}
N 605 285 736 285 {lab=VX}
N 736 285 770 285 {lab=VX}
C {devices/lab_pin.sym} 770 285 0 1 {name=L29 lab=VX}
N 605 285 605 368 {lab=VX}
N 870 235 870 300 {lab=A}
N 870 300 870 368 {lab=A}
N 870 300 965 300 {lab=A}
N 965 300 965 245 {lab=A}
N 965 245 965 207 {lab=A}
C {devices/lab_pin.sym} 965 245 0 1 {name=L30 lab=A}
N 965 207 1110 207 {lab=A}
C {LDO_POLY.sym} 1010 300 0 0 {name=XRZ w=0.35 l=4.955 mult=1}
N 965 300 980 300 {lab=A}
C {devices/lab_pin.sym} 1010 325 0 0 {name=L31 lab=VSS}
C {LDO_MIM.sym} 1085 300 0 0 {name=XCC w=21.05 l=21.05 mf=1 m=1}
N 1040 300 1055 300 {lab=CZ}
N 1040 300 1040 338 {lab=CZ}
C {devices/lab_pin.sym} 1040 338 0 1 {name=L32 lab=CZ}
N 1115 300 1150 300 {lab=OUT}
N 1150 247 1150 300 {lab=OUT}
N 1150 300 1150 420 {lab=OUT}
N 1150 300 1260 300 {lab=OUT}
C {devices/opin.sym} 1260 300 0 0 {name=P_OUT lab=OUT}
N 605 448 605 493 {lab=TAIL}
N 870 448 870 493 {lab=TAIL}
N 605 493 740 493 {lab=TAIL}
N 740 493 870 493 {lab=TAIL}
N 870 493 909 493 {lab=TAIL}
C {devices/lab_pin.sym} 909 493 0 1 {name=L33 lab=TAIL}
N 740 493 740 520 {lab=TAIL}
N 740 600 740 643 {lab=VSS}
N 740 643 740 672 {lab=VSS}
N 740 643 1150 643 {lab=VSS}
N 1150 500 1150 643 {lab=VSS}
