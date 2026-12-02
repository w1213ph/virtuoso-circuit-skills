v {xschem version=3.4.4 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {SKY130 low-dropout regulator} 70 20 0 0 0.48 0.48 {}
T {Buffered pass gate} 72 67 0 0 0.27 0.27 {}
T {Bias} 85 127 0 0 0.3 0.3 {}
T {Error amplifier} 440 127 0 0 0.3 0.3 {}
T {Pass bank} 1585 127 0 0 0.3 0.3 {}
C {LDO_PMOS.sym} 210 230 0 0 {name=XPBIAS w=1.5 l=1.5 nf=1 ad=0.45 as=0.45 pd=3.6 ps=3.6 m=1}
N 240 230 268 230 {lab=VIN}
C {LDO_NET.sym} 268 230 0 1 {name=L1 lab=VIN display=VIN}
N 210 190 210 166 {lab=VIN}
C {LDO_NET.sym} 210 166 0 0 {name=L2 lab=VIN display=VIN}
N 170 230 144 230 {lab=BP}
N 144 230 144 307 {lab=BP}
N 144 307 210 307 {lab=BP}
N 210 307 210 270 {lab=BP}
N 210 307 210 338 {lab=BP}
C {LDO_NET.sym} 210 338 0 1 {name=L3 lab=BP display=BP}
C {LDO_PMOS.sym} 655 202 0 0 {name=XPTAIL w=1.5 l=1.5 nf=1 ad=0.45 as=0.45 pd=3.6 ps=3.6 m=1}
N 615 202 578 202 {lab=BP}
C {LDO_NET.sym} 578 202 0 0 {name=L4 lab=BP display=BP}
N 685 202 713 202 {lab=VIN}
C {LDO_NET.sym} 713 202 0 1 {name=L5 lab=VIN display=VIN}
N 655 162 655 90 {lab=VIN}
C {devices/iopin.sym} 655 90 3 0 {name=P_VIN lab=VIN}
N 655 242 655 266 {lab=TAIL}
N 655 266 520 266 {lab=TAIL}
N 520 266 520 290 {lab=TAIL}
N 655 266 790 266 {lab=TAIL}
N 790 266 790 290 {lab=TAIL}
C {LDO_NET.sym} 655 266 0 1 {name=L6 lab=TAIL display=TAIL}
C {LDO_PMOS.sym} 520 330 0 0 {name=XIN1 w=10 l=1 nf=1 ad=3 as=3 pd=20.6 ps=20.6 m=1}
N 550 330 578 330 {lab=VIN}
C {LDO_NET.sym} 578 330 0 1 {name=L7 lab=VIN display=VIN}
N 480 330 335 330 {lab=VREF}
C {devices/ipin.sym} 335 330 0 0 {name=P_VREF lab=VREF}
C {LDO_NMOS.sym} 520 535 0 1 {name=XNREF w=4 l=1 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6 m=1}
N 490 535 462 535 {lab=VSS}
C {LDO_NET.sym} 462 535 0 0 {name=L8 lab=VSS display=VSS}
N 520 370 520 490 {lab=MIR}
N 520 490 520 495 {lab=MIR}
N 520 575 520 625 {lab=VSS}
C {LDO_PMOS.sym} 790 330 0 1 {name=XIN2 w=10 l=1 nf=1 ad=3 as=3 pd=20.6 ps=20.6 m=1}
N 760 330 732 330 {lab=VIN}
C {LDO_NET.sym} 732 330 0 0 {name=L9 lab=VIN display=VIN}
N 830 330 900 330 {lab=FBSENSE}
C {LDO_NET.sym} 900 330 0 1 {name=L10 lab=FBSENSE display=FBSENSE}
C {LDO_NMOS.sym} 790 535 0 0 {name=XNOUT w=4 l=1 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6 m=1}
N 820 535 848 535 {lab=VSS}
C {LDO_NET.sym} 848 535 0 1 {name=L11 lab=VSS display=VSS}
N 790 370 790 490 {lab=PRE}
N 790 490 790 495 {lab=PRE}
N 790 575 790 625 {lab=VSS}
N 790 490 874 490 {lab=PRE}
C {LDO_NET.sym} 874 490 0 1 {name=L12 lab=PRE display=PRE}
N 520 490 596 490 {lab=MIR}
N 596 490 596 535 {lab=MIR}
N 560 535 596 535 {lab=MIR}
N 596 535 750 535 {lab=MIR}
C {LDO_NET.sym} 596 490 0 1 {name=L13 lab=MIR display=MIR}
N 520 625 655 625 {lab=VSS}
N 655 625 790 625 {lab=VSS}
N 655 625 655 663 {lab=VSS}
C {devices/iopin.sym} 655 663 1 0 {name=P_VSS lab=VSS}
T {Pair W/L 10/1 um} 420 673 0 0 0.24 0.24 {}
T {Mirror W/L 4/1 um} 690 673 0 0 0.24 0.24 {}
C {LDO_PMOS.sym} 1745 280 0 0 {name=XPASS w=5 l=0.15 nf=1 ad=1.5 as=1.5 pd=10.6 ps=10.6 m=16}
N 1775 280 1803 280 {lab=VIN}
C {LDO_NET.sym} 1803 280 0 1 {name=L14 lab=VIN display=VIN}
N 1745 240 1745 205 {lab=VIN}
C {LDO_NET.sym} 1745 205 0 0 {name=L15 lab=VIN display=VIN}
N 1745 320 1745 365 {lab=VOUT}
N 1745 365 1975 365 {lab=VOUT}
C {devices/opin.sym} 1975 365 0 0 {name=P_VOUT lab=VOUT}
T {16 x W/L 5/0.15 um} 1655 443 0 0 0.24 0.24 {}
T {Total width 80 um, body tied to VIN} 1655 475 0 0 0.24 0.24 {}
T {Gate driver} 990 127 0 0 0.3 0.3 {}
C {LDO_PMOS.sym} 1135 275 0 0 {name=XPDRV w=12 l=0.5 nf=1 ad=3.6 as=3.6 pd=24.6 ps=24.6 m=1}
N 1095 275 1058 275 {lab=PRE}
C {LDO_NET.sym} 1058 275 0 0 {name=L16 lab=PRE display=PRE}
N 1165 275 1193 275 {lab=VIN}
C {LDO_NET.sym} 1193 275 0 1 {name=L17 lab=VIN display=VIN}
C {LDO_NMOS.sym} 1135 465 0 0 {name=XNDRV w=6 l=1 nf=1 ad=1.8 as=1.8 pd=12.6 ps=12.6 m=1}
N 1095 465 1058 465 {lab=BN}
C {LDO_NET.sym} 1058 465 0 0 {name=L18 lab=BN display=BN}
N 1165 465 1193 465 {lab=VSS}
C {LDO_NET.sym} 1193 465 0 1 {name=L19 lab=VSS display=VSS}
N 1135 235 1135 201 {lab=VIN}
C {LDO_NET.sym} 1135 201 0 0 {name=L20 lab=VIN display=VIN}
N 1135 505 1135 575 {lab=VSS}
C {LDO_NET.sym} 1135 575 0 0 {name=L21 lab=VSS display=VSS}
N 1135 315 1135 375 {lab=GATE}
N 1135 375 1135 425 {lab=GATE}
N 1135 375 1210 375 {lab=GATE}
C {LDO_NET.sym} 1210 375 0 1 {name=L22 lab=GATE display=GATE}
C {LDO_PMOS.sym} 1400 275 0 0 {name=XPBN w=1.5 l=1.5 nf=1 ad=0.45 as=0.45 pd=3.6 ps=3.6 m=1}
N 1360 275 1323 275 {lab=BP}
C {LDO_NET.sym} 1323 275 0 0 {name=L23 lab=BP display=BP}
N 1430 275 1458 275 {lab=VIN}
C {LDO_NET.sym} 1458 275 0 1 {name=L24 lab=VIN display=VIN}
C {LDO_NMOS.sym} 1400 465 0 0 {name=XNBN w=2 l=1 nf=1 ad=0.6 as=0.6 pd=4.6 ps=4.6 m=1}
N 1430 465 1458 465 {lab=VSS}
C {LDO_NET.sym} 1458 465 0 1 {name=L25 lab=VSS display=VSS}
N 1400 235 1400 201 {lab=VIN}
C {LDO_NET.sym} 1400 201 0 0 {name=L26 lab=VIN display=VIN}
N 1400 505 1400 575 {lab=VSS}
C {LDO_NET.sym} 1400 575 0 0 {name=L27 lab=VSS display=VSS}
N 1400 315 1400 375 {lab=BN}
N 1400 375 1400 425 {lab=BN}
N 1400 375 1320 375 {lab=BN}
N 1320 375 1320 465 {lab=BN}
N 1320 465 1360 465 {lab=BN}
N 1320 375 1288 375 {lab=BN}
C {LDO_NET.sym} 1288 375 0 0 {name=L28 lab=BN display=BN}
N 1705 280 1633 280 {lab=GATE}
C {LDO_NET.sym} 1633 280 0 0 {name=L29 lab=GATE display=GATE}
T {Bias current setting} 75 716 0 0 0.3 0.3 {}
C {LDO_POLY.sym} 131 795 0 0 {name=XBIAS1 w=0.35 l=35.427585 mult=1}
N 131 820 131 833 {lab=VSS}
C {LDO_NET.sym} 131 833 0 1 {name=L30 lab=VSS display=VSS}
N 75 795 101 795 {lab=BP}
C {LDO_POLY.sym} 243 795 0 0 {name=XBIAS2 w=0.35 l=35.427585 mult=1}
N 243 820 243 833 {lab=VSS}
C {LDO_NET.sym} 243 833 0 1 {name=L31 lab=VSS display=VSS}
N 161 795 213 795 {lab=BIAS_1}
C {LDO_NET.sym} 187 795 0 1 {name=L32 lab=BIAS_1 display=" "}
C {LDO_POLY.sym} 355 795 0 0 {name=XBIAS3 w=0.35 l=35.427585 mult=1}
N 355 820 355 833 {lab=VSS}
C {LDO_NET.sym} 355 833 0 1 {name=L33 lab=VSS display=VSS}
N 273 795 325 795 {lab=BIAS_2}
C {LDO_NET.sym} 299 795 0 1 {name=L34 lab=BIAS_2 display=" "}
C {LDO_POLY.sym} 467 795 0 0 {name=XBIAS4 w=0.35 l=35.427585 mult=1}
N 467 820 467 833 {lab=VSS}
C {LDO_NET.sym} 467 833 0 1 {name=L35 lab=VSS display=VSS}
N 385 795 437 795 {lab=BIAS_3}
C {LDO_NET.sym} 411 795 0 1 {name=L36 lab=BIAS_3 display=" "}
C {LDO_POLY.sym} 579 795 0 0 {name=XBIAS5 w=0.35 l=35.427585 mult=1}
N 579 820 579 833 {lab=VSS}
C {LDO_NET.sym} 579 833 0 1 {name=L37 lab=VSS display=VSS}
N 497 795 549 795 {lab=BIAS_4}
C {LDO_NET.sym} 523 795 0 1 {name=L38 lab=BIAS_4 display=" "}
N 609 795 635 795 {lab=VSS}
C {LDO_NET.sym} 75 795 0 0 {name=L39 lab=BP display=BP}
C {LDO_NET.sym} 635 795 0 1 {name=L40 lab=VSS display=VSS}
T {Nominal bias resistance 200 kohm} 75 872 0 0 0.24 0.24 {}
T {Output feedback divider} 995 716 0 0 0.3 0.3 {}
C {LDO_POLY.sym} 1125 795 0 0 {name=XFB11 w=0.35 l=21.044399 mult=1}
N 1125 820 1125 833 {lab=VSS}
C {LDO_NET.sym} 1125 833 0 1 {name=L41 lab=VSS display=VSS}
N 995 795 1095 795 {lab=VOUT}
N 1155 795 1255 795 {lab=FBSENSE}
C {LDO_POLY.sym} 1125 930 0 1 {name=XFB21 w=0.35 l=21.044399 mult=1}
N 1125 955 1125 968 {lab=VSS}
C {LDO_NET.sym} 1125 968 0 1 {name=L42 lab=VSS display=VSS}
N 1255 930 1155 930 {lab=FBSENSE}
N 1095 930 995 930 {lab=VSS}
N 1255 795 1255 862 {lab=FBSENSE}
N 1255 862 1255 930 {lab=FBSENSE}
N 1255 862 1300 862 {lab=FBSENSE}
C {LDO_NET.sym} 1300 862 0 1 {name=L43 lab=FBSENSE display=FBSENSE}
C {LDO_NET.sym} 995 795 0 0 {name=L44 lab=VOUT display=VOUT}
C {LDO_NET.sym} 995 930 0 0 {name=L45 lab=VSS display=VSS}
T {Equal sections establish VOUT near twice VREF} 995 1014 0 0 0.24 0.24 {}
T {Main compensation} 75 934 0 0 0.3 0.3 {}
C {LDO_NET.sym} 75 997 0 0 {name=L46 lab=PRE display=PRE}
C {LDO_POLY.sym} 180 997 0 0 {name=XCOMPR1 w=0.35 l=21.943348 mult=1}
N 180 1022 180 1035 {lab=VSS}
C {LDO_NET.sym} 180 1035 0 1 {name=L47 lab=VSS display=VSS}
N 75 997 150 997 {lab=PRE}
C {LDO_MIM.sym} 390 997 0 0 {name=XCOMP w=19.36 l=19.36 mf=1 m=4}
N 210 997 360 997 {lab=COMP_R}
C {LDO_NET.sym} 285 997 0 1 {name=L48 lab=COMP_R display=" "}
N 420 997 495 997 {lab=GATE}
C {LDO_NET.sym} 495 997 0 1 {name=L49 lab=GATE display=GATE}
T {Nominal 3 pF with 25 kohm series} 75 1059 0 0 0.24 0.24 {}
T {4 MIM units, 19.36 x 19.36 um each} 415 1059 0 0 0.24 0.24 {}
T {Outer compensation} 75 1081 0 0 0.3 0.3 {}
C {LDO_NET.sym} 75 1144 0 0 {name=L50 lab=GATE display=GATE}
C {LDO_POLY.sym} 132 1144 0 0 {name=XOUTERR1 w=0.35 l=34.571443 mult=1}
N 132 1169 132 1182 {lab=VSS}
C {LDO_NET.sym} 132 1182 0 1 {name=L51 lab=VSS display=VSS}
N 75 1144 102 1144 {lab=GATE}
C {LDO_POLY.sym} 247 1144 0 0 {name=XOUTERR2 w=0.35 l=34.571443 mult=1}
N 247 1169 247 1182 {lab=VSS}
C {LDO_NET.sym} 247 1182 0 1 {name=L52 lab=VSS display=VSS}
N 162 1144 217 1144 {lab=OUTERR_1}
C {LDO_NET.sym} 189 1144 0 1 {name=L53 lab=OUTERR_1 display=" "}
C {LDO_POLY.sym} 362 1144 0 0 {name=XOUTERR3 w=0.35 l=34.571443 mult=1}
N 362 1169 362 1182 {lab=VSS}
C {LDO_NET.sym} 362 1182 0 1 {name=L54 lab=VSS display=VSS}
N 277 1144 332 1144 {lab=OUTERR_2}
C {LDO_NET.sym} 304 1144 0 1 {name=L55 lab=OUTERR_2 display=" "}
C {LDO_POLY.sym} 477 1144 0 0 {name=XOUTERR4 w=0.35 l=34.571443 mult=1}
N 477 1169 477 1182 {lab=VSS}
C {LDO_NET.sym} 477 1182 0 1 {name=L56 lab=VSS display=VSS}
N 392 1144 447 1144 {lab=OUTERR_3}
C {LDO_NET.sym} 419 1144 0 1 {name=L57 lab=OUTERR_3 display=" "}
C {LDO_POLY.sym} 592 1144 0 0 {name=XOUTERR5 w=0.35 l=34.571443 mult=1}
N 592 1169 592 1182 {lab=VSS}
C {LDO_NET.sym} 592 1182 0 1 {name=L58 lab=VSS display=VSS}
N 507 1144 562 1144 {lab=OUTERR_4}
C {LDO_NET.sym} 534 1144 0 1 {name=L59 lab=OUTERR_4 display=" "}
C {LDO_POLY.sym} 707 1144 0 0 {name=XOUTERR6 w=0.35 l=34.571443 mult=1}
N 707 1169 707 1182 {lab=VSS}
C {LDO_NET.sym} 707 1182 0 1 {name=L60 lab=VSS display=VSS}
N 622 1144 677 1144 {lab=OUTERR_5}
C {LDO_NET.sym} 649 1144 0 1 {name=L61 lab=OUTERR_5 display=" "}
C {LDO_POLY.sym} 822 1144 0 0 {name=XOUTERR7 w=0.35 l=34.571443 mult=1}
N 822 1169 822 1182 {lab=VSS}
C {LDO_NET.sym} 822 1182 0 1 {name=L62 lab=VSS display=VSS}
N 737 1144 792 1144 {lab=OUTERR_6}
C {LDO_NET.sym} 764 1144 0 1 {name=L63 lab=OUTERR_6 display=" "}
N 852 1144 880 1144 {lab=OUTERR_7}
N 880 1144 880 1244 {lab=OUTERR_7}
C {LDO_NET.sym} 880 1194 0 0 {name=L64 lab=OUTERR_7 display=" "}
C {LDO_POLY.sym} 823 1244 0 1 {name=XOUTERR8 w=0.35 l=34.571443 mult=1}
N 823 1269 823 1282 {lab=VSS}
C {LDO_NET.sym} 823 1282 0 1 {name=L65 lab=VSS display=VSS}
N 880 1244 853 1244 {lab=OUTERR_7}
C {LDO_POLY.sym} 708 1244 0 1 {name=XOUTERR9 w=0.35 l=34.571443 mult=1}
N 708 1269 708 1282 {lab=VSS}
C {LDO_NET.sym} 708 1282 0 1 {name=L66 lab=VSS display=VSS}
N 793 1244 738 1244 {lab=OUTERR_8}
C {LDO_NET.sym} 765 1244 0 1 {name=L67 lab=OUTERR_8 display=" "}
C {LDO_POLY.sym} 593 1244 0 1 {name=XOUTERR10 w=0.35 l=34.571443 mult=1}
N 593 1269 593 1282 {lab=VSS}
C {LDO_NET.sym} 593 1282 0 1 {name=L68 lab=VSS display=VSS}
N 678 1244 623 1244 {lab=OUTERR_9}
C {LDO_NET.sym} 650 1244 0 1 {name=L69 lab=OUTERR_9 display=" "}
C {LDO_POLY.sym} 478 1244 0 1 {name=XOUTERR11 w=0.35 l=34.571443 mult=1}
N 478 1269 478 1282 {lab=VSS}
C {LDO_NET.sym} 478 1282 0 1 {name=L70 lab=VSS display=VSS}
N 563 1244 508 1244 {lab=OUTERR_10}
C {LDO_NET.sym} 535 1244 0 1 {name=L71 lab=OUTERR_10 display=" "}
C {LDO_POLY.sym} 363 1244 0 1 {name=XOUTERR12 w=0.35 l=34.571443 mult=1}
N 363 1269 363 1282 {lab=VSS}
C {LDO_NET.sym} 363 1282 0 1 {name=L72 lab=VSS display=VSS}
N 448 1244 393 1244 {lab=OUTERR_11}
C {LDO_NET.sym} 420 1244 0 1 {name=L73 lab=OUTERR_11 display=" "}
C {LDO_POLY.sym} 248 1244 0 1 {name=XOUTERR13 w=0.35 l=34.571443 mult=1}
N 248 1269 248 1282 {lab=VSS}
C {LDO_NET.sym} 248 1282 0 1 {name=L74 lab=VSS display=VSS}
N 333 1244 278 1244 {lab=OUTERR_12}
C {LDO_NET.sym} 305 1244 0 1 {name=L75 lab=OUTERR_12 display=" "}
C {LDO_POLY.sym} 133 1244 0 1 {name=XOUTERR14 w=0.35 l=34.571443 mult=1}
N 133 1269 133 1282 {lab=VSS}
C {LDO_NET.sym} 133 1282 0 1 {name=L76 lab=VSS display=VSS}
N 218 1244 163 1244 {lab=OUTERR_13}
C {LDO_NET.sym} 190 1244 0 1 {name=L77 lab=OUTERR_13 display=" "}
N 103 1244 75 1244 {lab=OUTERR_14}
N 75 1244 75 1344 {lab=OUTERR_14}
C {LDO_NET.sym} 75 1294 0 0 {name=L78 lab=OUTERR_14 display=" "}
C {LDO_POLY.sym} 132 1344 0 0 {name=XOUTERR15 w=0.35 l=34.571443 mult=1}
N 132 1369 132 1382 {lab=VSS}
C {LDO_NET.sym} 132 1382 0 1 {name=L79 lab=VSS display=VSS}
N 75 1344 102 1344 {lab=OUTERR_14}
C {LDO_POLY.sym} 247 1344 0 0 {name=XOUTERR16 w=0.35 l=34.571443 mult=1}
N 247 1369 247 1382 {lab=VSS}
C {LDO_NET.sym} 247 1382 0 1 {name=L80 lab=VSS display=VSS}
N 162 1344 217 1344 {lab=OUTERR_15}
C {LDO_NET.sym} 189 1344 0 1 {name=L81 lab=OUTERR_15 display=" "}
C {LDO_POLY.sym} 362 1344 0 0 {name=XOUTERR17 w=0.35 l=34.571443 mult=1}
N 362 1369 362 1382 {lab=VSS}
C {LDO_NET.sym} 362 1382 0 1 {name=L82 lab=VSS display=VSS}
N 277 1344 332 1344 {lab=OUTERR_16}
C {LDO_NET.sym} 304 1344 0 1 {name=L83 lab=OUTERR_16 display=" "}
C {LDO_POLY.sym} 477 1344 0 0 {name=XOUTERR18 w=0.35 l=34.571443 mult=1}
N 477 1369 477 1382 {lab=VSS}
C {LDO_NET.sym} 477 1382 0 1 {name=L84 lab=VSS display=VSS}
N 392 1344 447 1344 {lab=OUTERR_17}
C {LDO_NET.sym} 419 1344 0 1 {name=L85 lab=OUTERR_17 display=" "}
C {LDO_POLY.sym} 592 1344 0 0 {name=XOUTERR19 w=0.35 l=34.571443 mult=1}
N 592 1369 592 1382 {lab=VSS}
C {LDO_NET.sym} 592 1382 0 1 {name=L86 lab=VSS display=VSS}
N 507 1344 562 1344 {lab=OUTERR_18}
C {LDO_NET.sym} 534 1344 0 1 {name=L87 lab=OUTERR_18 display=" "}
C {LDO_POLY.sym} 707 1344 0 0 {name=XOUTERR20 w=0.35 l=34.571443 mult=1}
N 707 1369 707 1382 {lab=VSS}
C {LDO_NET.sym} 707 1382 0 1 {name=L88 lab=VSS display=VSS}
N 622 1344 677 1344 {lab=OUTERR_19}
C {LDO_NET.sym} 649 1344 0 1 {name=L89 lab=OUTERR_19 display=" "}
C {LDO_POLY.sym} 822 1344 0 0 {name=XOUTERR21 w=0.35 l=34.571443 mult=1}
N 822 1369 822 1382 {lab=VSS}
C {LDO_NET.sym} 822 1382 0 1 {name=L90 lab=VSS display=VSS}
N 737 1344 792 1344 {lab=OUTERR_20}
C {LDO_NET.sym} 764 1344 0 1 {name=L91 lab=OUTERR_20 display=" "}
N 852 1344 880 1344 {lab=OUTER_R}
N 880 1344 880 1444 {lab=OUTER_R}
C {LDO_NET.sym} 880 1394 0 0 {name=L92 lab=OUTER_R display=" "}
C {LDO_MIM.sym} 478 1444 0 1 {name=XOUTER w=20 l=20 mf=1 m=30}
N 880 1444 508 1444 {lab=OUTER_R}
N 448 1444 75 1444 {lab=VOUT}
C {LDO_NET.sym} 75 1444 0 0 {name=L93 lab=VOUT display=VOUT}
T {Nominal 24 pF with 820 kohm series} 75 1506 0 0 0.24 0.24 {}
T {30 MIM units, 20 x 20 um each} 415 1506 0 0 0.24 0.24 {}
