v {xschem version=3.4.4 file_version=1.2}
G {}
K {}
V {}
S {}
E {}
T {SKY130 low-dropout regulator} 70 20 0 0 0.48 0.48 {}
T {Direct pass gate} 72 67 0 0 0.27 0.27 {}
T {Bias} 85 127 0 0 0.3 0.3 {}
T {Error amplifier} 440 127 0 0 0.3 0.3 {}
T {Pass bank} 1100 127 0 0 0.3 0.3 {}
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
C {LDO_PMOS.sym} 520 330 0 0 {name=XIN2 w=18 l=1 nf=1 ad=5.4 as=5.4 pd=36.6 ps=36.6 m=1}
N 550 330 578 330 {lab=VIN}
C {LDO_NET.sym} 578 330 0 1 {name=L7 lab=VIN display=VIN}
N 480 330 335 330 {lab=VREF}
C {devices/ipin.sym} 335 330 0 0 {name=P_VREF lab=VREF}
C {LDO_NMOS.sym} 520 535 0 1 {name=XNOUT w=4 l=1 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6 m=1}
N 490 535 462 535 {lab=VSS}
C {LDO_NET.sym} 462 535 0 0 {name=L8 lab=VSS display=VSS}
N 520 370 520 490 {lab=GATE}
N 520 490 520 495 {lab=GATE}
N 520 575 520 625 {lab=VSS}
N 520 490 436 490 {lab=GATE}
C {LDO_NET.sym} 436 490 0 0 {name=L9 lab=GATE display=GATE}
C {LDO_PMOS.sym} 790 330 0 1 {name=XIN1 w=18 l=1 nf=1 ad=5.4 as=5.4 pd=36.6 ps=36.6 m=1}
N 760 330 732 330 {lab=VIN}
C {LDO_NET.sym} 732 330 0 0 {name=L10 lab=VIN display=VIN}
N 830 330 900 330 {lab=FBSENSE}
C {LDO_NET.sym} 900 330 0 1 {name=L11 lab=FBSENSE display=FBSENSE}
C {LDO_NMOS.sym} 790 535 0 0 {name=XNREF w=4 l=1 nf=1 ad=1.2 as=1.2 pd=8.6 ps=8.6 m=1}
N 820 535 848 535 {lab=VSS}
C {LDO_NET.sym} 848 535 0 1 {name=L12 lab=VSS display=VSS}
N 790 370 790 490 {lab=MIR}
N 790 490 790 495 {lab=MIR}
N 790 575 790 625 {lab=VSS}
N 790 490 714 490 {lab=MIR}
N 714 490 714 535 {lab=MIR}
N 750 535 714 535 {lab=MIR}
N 714 535 560 535 {lab=MIR}
C {LDO_NET.sym} 714 490 0 0 {name=L13 lab=MIR display=MIR}
N 520 625 655 625 {lab=VSS}
N 655 625 790 625 {lab=VSS}
N 655 625 655 663 {lab=VSS}
C {devices/iopin.sym} 655 663 1 0 {name=P_VSS lab=VSS}
T {Pair W/L 18/1 um} 420 673 0 0 0.24 0.24 {}
T {Mirror W/L 4/1 um} 690 673 0 0 0.24 0.24 {}
C {LDO_PMOS.sym} 1245 280 0 0 {name=XPASS w=5 l=0.15 nf=1 ad=1.5 as=1.5 pd=10.6 ps=10.6 m=16}
N 1275 280 1303 280 {lab=VIN}
C {LDO_NET.sym} 1303 280 0 1 {name=L14 lab=VIN display=VIN}
N 1245 240 1245 205 {lab=VIN}
C {LDO_NET.sym} 1245 205 0 0 {name=L15 lab=VIN display=VIN}
N 1245 320 1245 365 {lab=VOUT}
N 1245 365 1475 365 {lab=VOUT}
C {devices/opin.sym} 1475 365 0 0 {name=P_VOUT lab=VOUT}
T {16 x W/L 5/0.15 um} 1155 443 0 0 0.24 0.24 {}
T {Total width 80 um, body tied to VIN} 1155 475 0 0 0.24 0.24 {}
N 1205 280 1133 280 {lab=GATE}
C {LDO_NET.sym} 1133 280 0 0 {name=L16 lab=GATE display=GATE}
T {Bias current setting} 75 716 0 0 0.3 0.3 {}
C {LDO_POLY.sym} 131 795 0 0 {name=XBIAS1 w=0.35 l=35.427585 mult=1}
N 131 820 131 833 {lab=VSS}
C {LDO_NET.sym} 131 833 0 1 {name=L17 lab=VSS display=VSS}
N 75 795 101 795 {lab=BP}
C {LDO_POLY.sym} 243 795 0 0 {name=XBIAS2 w=0.35 l=35.427585 mult=1}
N 243 820 243 833 {lab=VSS}
C {LDO_NET.sym} 243 833 0 1 {name=L18 lab=VSS display=VSS}
N 161 795 213 795 {lab=BIAS_1}
C {LDO_NET.sym} 187 795 0 1 {name=L19 lab=BIAS_1 display=" "}
C {LDO_POLY.sym} 355 795 0 0 {name=XBIAS3 w=0.35 l=35.427585 mult=1}
N 355 820 355 833 {lab=VSS}
C {LDO_NET.sym} 355 833 0 1 {name=L20 lab=VSS display=VSS}
N 273 795 325 795 {lab=BIAS_2}
C {LDO_NET.sym} 299 795 0 1 {name=L21 lab=BIAS_2 display=" "}
C {LDO_POLY.sym} 467 795 0 0 {name=XBIAS4 w=0.35 l=35.427585 mult=1}
N 467 820 467 833 {lab=VSS}
C {LDO_NET.sym} 467 833 0 1 {name=L22 lab=VSS display=VSS}
N 385 795 437 795 {lab=BIAS_3}
C {LDO_NET.sym} 411 795 0 1 {name=L23 lab=BIAS_3 display=" "}
C {LDO_POLY.sym} 579 795 0 0 {name=XBIAS5 w=0.35 l=35.427585 mult=1}
N 579 820 579 833 {lab=VSS}
C {LDO_NET.sym} 579 833 0 1 {name=L24 lab=VSS display=VSS}
N 497 795 549 795 {lab=BIAS_4}
C {LDO_NET.sym} 523 795 0 1 {name=L25 lab=BIAS_4 display=" "}
N 609 795 635 795 {lab=VSS}
C {LDO_NET.sym} 75 795 0 0 {name=L26 lab=BP display=BP}
C {LDO_NET.sym} 635 795 0 1 {name=L27 lab=VSS display=VSS}
T {Nominal bias resistance 200 kohm} 75 872 0 0 0.24 0.24 {}
T {Output feedback divider} 995 716 0 0 0.3 0.3 {}
C {LDO_POLY.sym} 1125 795 0 0 {name=XFB11 w=0.35 l=13.737741 mult=1}
N 1125 820 1125 833 {lab=VSS}
C {LDO_NET.sym} 1125 833 0 1 {name=L28 lab=VSS display=VSS}
N 995 795 1095 795 {lab=VOUT}
N 1155 795 1255 795 {lab=FBSENSE}
C {LDO_POLY.sym} 1125 930 0 1 {name=XFB21 w=0.35 l=13.852806 mult=1}
N 1125 955 1125 968 {lab=VSS}
C {LDO_NET.sym} 1125 968 0 1 {name=L29 lab=VSS display=VSS}
N 1255 930 1155 930 {lab=FBSENSE}
N 1095 930 995 930 {lab=VSS}
N 1255 795 1255 862 {lab=FBSENSE}
N 1255 862 1255 930 {lab=FBSENSE}
N 1255 862 1300 862 {lab=FBSENSE}
C {LDO_NET.sym} 1300 862 0 1 {name=L30 lab=FBSENSE display=FBSENSE}
C {LDO_NET.sym} 995 795 0 0 {name=L31 lab=VOUT display=VOUT}
C {LDO_NET.sym} 995 930 0 0 {name=L32 lab=VSS display=VSS}
T {Nominal upper/lower 15.872/16 kohm} 995 1014 0 0 0.24 0.24 {}
T {Main compensation} 75 934 0 0 0.3 0.3 {}
C {LDO_NET.sym} 75 997 0 0 {name=L33 lab=GATE display=GATE}
C {LDO_POLY.sym} 132 997 0 0 {name=XCOMPR1 w=0.35 l=34.882767 mult=1}
N 132 1022 132 1035 {lab=VSS}
C {LDO_NET.sym} 132 1035 0 1 {name=L34 lab=VSS display=VSS}
N 75 997 102 997 {lab=GATE}
C {LDO_POLY.sym} 247 997 0 0 {name=XCOMPR2 w=0.35 l=34.882767 mult=1}
N 247 1022 247 1035 {lab=VSS}
C {LDO_NET.sym} 247 1035 0 1 {name=L35 lab=VSS display=VSS}
N 162 997 217 997 {lab=COMPR_1}
C {LDO_NET.sym} 189 997 0 1 {name=L36 lab=COMPR_1 display=" "}
C {LDO_POLY.sym} 362 997 0 0 {name=XCOMPR3 w=0.35 l=34.882767 mult=1}
N 362 1022 362 1035 {lab=VSS}
C {LDO_NET.sym} 362 1035 0 1 {name=L37 lab=VSS display=VSS}
N 277 997 332 997 {lab=COMPR_2}
C {LDO_NET.sym} 304 997 0 1 {name=L38 lab=COMPR_2 display=" "}
C {LDO_POLY.sym} 477 997 0 0 {name=XCOMPR4 w=0.35 l=34.882767 mult=1}
N 477 1022 477 1035 {lab=VSS}
C {LDO_NET.sym} 477 1035 0 1 {name=L39 lab=VSS display=VSS}
N 392 997 447 997 {lab=COMPR_3}
C {LDO_NET.sym} 419 997 0 1 {name=L40 lab=COMPR_3 display=" "}
C {LDO_POLY.sym} 592 997 0 0 {name=XCOMPR5 w=0.35 l=34.882767 mult=1}
N 592 1022 592 1035 {lab=VSS}
C {LDO_NET.sym} 592 1035 0 1 {name=L41 lab=VSS display=VSS}
N 507 997 562 997 {lab=COMPR_4}
C {LDO_NET.sym} 534 997 0 1 {name=L42 lab=COMPR_4 display=" "}
C {LDO_POLY.sym} 707 997 0 0 {name=XCOMPR6 w=0.35 l=34.882767 mult=1}
N 707 1022 707 1035 {lab=VSS}
C {LDO_NET.sym} 707 1035 0 1 {name=L43 lab=VSS display=VSS}
N 622 997 677 997 {lab=COMPR_5}
C {LDO_NET.sym} 649 997 0 1 {name=L44 lab=COMPR_5 display=" "}
C {LDO_POLY.sym} 822 997 0 0 {name=XCOMPR7 w=0.35 l=34.882767 mult=1}
N 822 1022 822 1035 {lab=VSS}
C {LDO_NET.sym} 822 1035 0 1 {name=L45 lab=VSS display=VSS}
N 737 997 792 997 {lab=COMPR_6}
C {LDO_NET.sym} 764 997 0 1 {name=L46 lab=COMPR_6 display=" "}
N 852 997 880 997 {lab=COMPR_7}
N 880 997 880 1097 {lab=COMPR_7}
C {LDO_NET.sym} 880 1047 0 0 {name=L47 lab=COMPR_7 display=" "}
C {LDO_POLY.sym} 823 1097 0 1 {name=XCOMPR8 w=0.35 l=34.882767 mult=1}
N 823 1122 823 1135 {lab=VSS}
C {LDO_NET.sym} 823 1135 0 1 {name=L48 lab=VSS display=VSS}
N 880 1097 853 1097 {lab=COMPR_7}
C {LDO_POLY.sym} 708 1097 0 1 {name=XCOMPR9 w=0.35 l=34.882767 mult=1}
N 708 1122 708 1135 {lab=VSS}
C {LDO_NET.sym} 708 1135 0 1 {name=L49 lab=VSS display=VSS}
N 793 1097 738 1097 {lab=COMPR_8}
C {LDO_NET.sym} 765 1097 0 1 {name=L50 lab=COMPR_8 display=" "}
C {LDO_POLY.sym} 593 1097 0 1 {name=XCOMPR10 w=0.35 l=34.882767 mult=1}
N 593 1122 593 1135 {lab=VSS}
C {LDO_NET.sym} 593 1135 0 1 {name=L51 lab=VSS display=VSS}
N 678 1097 623 1097 {lab=COMPR_9}
C {LDO_NET.sym} 650 1097 0 1 {name=L52 lab=COMPR_9 display=" "}
C {LDO_POLY.sym} 478 1097 0 1 {name=XCOMPR11 w=0.35 l=34.882767 mult=1}
N 478 1122 478 1135 {lab=VSS}
C {LDO_NET.sym} 478 1135 0 1 {name=L53 lab=VSS display=VSS}
N 563 1097 508 1097 {lab=COMPR_10}
C {LDO_NET.sym} 535 1097 0 1 {name=L54 lab=COMPR_10 display=" "}
C {LDO_POLY.sym} 363 1097 0 1 {name=XCOMPR12 w=0.35 l=34.882767 mult=1}
N 363 1122 363 1135 {lab=VSS}
C {LDO_NET.sym} 363 1135 0 1 {name=L55 lab=VSS display=VSS}
N 448 1097 393 1097 {lab=COMPR_11}
C {LDO_NET.sym} 420 1097 0 1 {name=L56 lab=COMPR_11 display=" "}
C {LDO_POLY.sym} 248 1097 0 1 {name=XCOMPR13 w=0.35 l=34.882767 mult=1}
N 248 1122 248 1135 {lab=VSS}
C {LDO_NET.sym} 248 1135 0 1 {name=L57 lab=VSS display=VSS}
N 333 1097 278 1097 {lab=COMPR_12}
C {LDO_NET.sym} 305 1097 0 1 {name=L58 lab=COMPR_12 display=" "}
C {LDO_POLY.sym} 133 1097 0 1 {name=XCOMPR14 w=0.35 l=34.882767 mult=1}
N 133 1122 133 1135 {lab=VSS}
C {LDO_NET.sym} 133 1135 0 1 {name=L59 lab=VSS display=VSS}
N 218 1097 163 1097 {lab=COMPR_13}
C {LDO_NET.sym} 190 1097 0 1 {name=L60 lab=COMPR_13 display=" "}
N 103 1097 75 1097 {lab=COMPR_14}
N 75 1097 75 1197 {lab=COMPR_14}
C {LDO_NET.sym} 75 1147 0 0 {name=L61 lab=COMPR_14 display=" "}
C {LDO_POLY.sym} 132 1197 0 0 {name=XCOMPR15 w=0.35 l=34.882767 mult=1}
N 132 1222 132 1235 {lab=VSS}
C {LDO_NET.sym} 132 1235 0 1 {name=L62 lab=VSS display=VSS}
N 75 1197 102 1197 {lab=COMPR_14}
C {LDO_POLY.sym} 247 1197 0 0 {name=XCOMPR16 w=0.35 l=34.882767 mult=1}
N 247 1222 247 1235 {lab=VSS}
C {LDO_NET.sym} 247 1235 0 1 {name=L63 lab=VSS display=VSS}
N 162 1197 217 1197 {lab=COMPR_15}
C {LDO_NET.sym} 189 1197 0 1 {name=L64 lab=COMPR_15 display=" "}
C {LDO_POLY.sym} 362 1197 0 0 {name=XCOMPR17 w=0.35 l=34.882767 mult=1}
N 362 1222 362 1235 {lab=VSS}
C {LDO_NET.sym} 362 1235 0 1 {name=L65 lab=VSS display=VSS}
N 277 1197 332 1197 {lab=COMPR_16}
C {LDO_NET.sym} 304 1197 0 1 {name=L66 lab=COMPR_16 display=" "}
C {LDO_POLY.sym} 477 1197 0 0 {name=XCOMPR18 w=0.35 l=34.882767 mult=1}
N 477 1222 477 1235 {lab=VSS}
C {LDO_NET.sym} 477 1235 0 1 {name=L67 lab=VSS display=VSS}
N 392 1197 447 1197 {lab=COMPR_17}
C {LDO_NET.sym} 419 1197 0 1 {name=L68 lab=COMPR_17 display=" "}
C {LDO_POLY.sym} 592 1197 0 0 {name=XCOMPR19 w=0.35 l=34.882767 mult=1}
N 592 1222 592 1235 {lab=VSS}
C {LDO_NET.sym} 592 1235 0 1 {name=L69 lab=VSS display=VSS}
N 507 1197 562 1197 {lab=COMPR_18}
C {LDO_NET.sym} 534 1197 0 1 {name=L70 lab=COMPR_18 display=" "}
C {LDO_POLY.sym} 707 1197 0 0 {name=XCOMPR20 w=0.35 l=34.882767 mult=1}
N 707 1222 707 1235 {lab=VSS}
C {LDO_NET.sym} 707 1235 0 1 {name=L71 lab=VSS display=VSS}
N 622 1197 677 1197 {lab=COMPR_19}
C {LDO_NET.sym} 649 1197 0 1 {name=L72 lab=COMPR_19 display=" "}
C {LDO_POLY.sym} 822 1197 0 0 {name=XCOMPR21 w=0.35 l=34.882767 mult=1}
N 822 1222 822 1235 {lab=VSS}
C {LDO_NET.sym} 822 1235 0 1 {name=L73 lab=VSS display=VSS}
N 737 1197 792 1197 {lab=COMPR_20}
C {LDO_NET.sym} 764 1197 0 1 {name=L74 lab=COMPR_20 display=" "}
N 852 1197 880 1197 {lab=COMPR_21}
N 880 1197 880 1297 {lab=COMPR_21}
C {LDO_NET.sym} 880 1247 0 0 {name=L75 lab=COMPR_21 display=" "}
C {LDO_POLY.sym} 823 1297 0 1 {name=XCOMPR22 w=0.35 l=34.882767 mult=1}
N 823 1322 823 1335 {lab=VSS}
C {LDO_NET.sym} 823 1335 0 1 {name=L76 lab=VSS display=VSS}
N 880 1297 853 1297 {lab=COMPR_21}
C {LDO_POLY.sym} 708 1297 0 1 {name=XCOMPR23 w=0.35 l=34.882767 mult=1}
N 708 1322 708 1335 {lab=VSS}
C {LDO_NET.sym} 708 1335 0 1 {name=L77 lab=VSS display=VSS}
N 793 1297 738 1297 {lab=COMPR_22}
C {LDO_NET.sym} 765 1297 0 1 {name=L78 lab=COMPR_22 display=" "}
C {LDO_POLY.sym} 593 1297 0 1 {name=XCOMPR24 w=0.35 l=34.882767 mult=1}
N 593 1322 593 1335 {lab=VSS}
C {LDO_NET.sym} 593 1335 0 1 {name=L79 lab=VSS display=VSS}
N 678 1297 623 1297 {lab=COMPR_23}
C {LDO_NET.sym} 650 1297 0 1 {name=L80 lab=COMPR_23 display=" "}
C {LDO_POLY.sym} 478 1297 0 1 {name=XCOMPR25 w=0.35 l=34.882767 mult=1}
N 478 1322 478 1335 {lab=VSS}
C {LDO_NET.sym} 478 1335 0 1 {name=L81 lab=VSS display=VSS}
N 563 1297 508 1297 {lab=COMPR_24}
C {LDO_NET.sym} 535 1297 0 1 {name=L82 lab=COMPR_24 display=" "}
C {LDO_POLY.sym} 363 1297 0 1 {name=XCOMPR26 w=0.35 l=34.882767 mult=1}
N 363 1322 363 1335 {lab=VSS}
C {LDO_NET.sym} 363 1335 0 1 {name=L83 lab=VSS display=VSS}
N 448 1297 393 1297 {lab=COMPR_25}
C {LDO_NET.sym} 420 1297 0 1 {name=L84 lab=COMPR_25 display=" "}
C {LDO_POLY.sym} 248 1297 0 1 {name=XCOMPR27 w=0.35 l=34.882767 mult=1}
N 248 1322 248 1335 {lab=VSS}
C {LDO_NET.sym} 248 1335 0 1 {name=L85 lab=VSS display=VSS}
N 333 1297 278 1297 {lab=COMPR_26}
C {LDO_NET.sym} 305 1297 0 1 {name=L86 lab=COMPR_26 display=" "}
C {LDO_POLY.sym} 133 1297 0 1 {name=XCOMPR28 w=0.35 l=34.882767 mult=1}
N 133 1322 133 1335 {lab=VSS}
C {LDO_NET.sym} 133 1335 0 1 {name=L87 lab=VSS display=VSS}
N 218 1297 163 1297 {lab=COMPR_27}
C {LDO_NET.sym} 190 1297 0 1 {name=L88 lab=COMPR_27 display=" "}
N 103 1297 75 1297 {lab=COMPR_28}
N 75 1297 75 1397 {lab=COMPR_28}
C {LDO_NET.sym} 75 1347 0 0 {name=L89 lab=COMPR_28 display=" "}
C {LDO_POLY.sym} 142 1397 0 0 {name=XCOMPR29 w=0.35 l=34.882767 mult=1}
N 142 1422 142 1435 {lab=VSS}
C {LDO_NET.sym} 142 1435 0 1 {name=L90 lab=VSS display=VSS}
N 75 1397 112 1397 {lab=COMPR_28}
C {LDO_POLY.sym} 276 1397 0 0 {name=XCOMPR30 w=0.35 l=34.882767 mult=1}
N 276 1422 276 1435 {lab=VSS}
C {LDO_NET.sym} 276 1435 0 1 {name=L91 lab=VSS display=VSS}
N 172 1397 246 1397 {lab=COMPR_29}
C {LDO_NET.sym} 209 1397 0 1 {name=L92 lab=COMPR_29 display=" "}
C {LDO_POLY.sym} 410 1397 0 0 {name=XCOMPR31 w=0.35 l=34.882767 mult=1}
N 410 1422 410 1435 {lab=VSS}
C {LDO_NET.sym} 410 1435 0 1 {name=L93 lab=VSS display=VSS}
N 306 1397 380 1397 {lab=COMPR_30}
C {LDO_NET.sym} 343 1397 0 1 {name=L94 lab=COMPR_30 display=" "}
C {LDO_POLY.sym} 544 1397 0 0 {name=XCOMPR32 w=0.35 l=34.882767 mult=1}
N 544 1422 544 1435 {lab=VSS}
C {LDO_NET.sym} 544 1435 0 1 {name=L95 lab=VSS display=VSS}
N 440 1397 514 1397 {lab=COMPR_31}
C {LDO_NET.sym} 477 1397 0 1 {name=L96 lab=COMPR_31 display=" "}
C {LDO_POLY.sym} 678 1397 0 0 {name=XCOMPR33 w=0.35 l=34.882767 mult=1}
N 678 1422 678 1435 {lab=VSS}
C {LDO_NET.sym} 678 1435 0 1 {name=L97 lab=VSS display=VSS}
N 574 1397 648 1397 {lab=COMPR_32}
C {LDO_NET.sym} 611 1397 0 1 {name=L98 lab=COMPR_32 display=" "}
C {LDO_MIM.sym} 812 1397 0 0 {name=XCOMP w=19.82 l=19.82 mf=1 m=28}
N 708 1397 782 1397 {lab=COMP_R}
C {LDO_NET.sym} 745 1397 0 1 {name=L99 lab=COMP_R display=" "}
N 842 1397 880 1397 {lab=VOUT}
C {LDO_NET.sym} 880 1397 0 1 {name=L100 lab=VOUT display=VOUT}
T {Nominal 22 pF with 1300 kohm series} 75 1459 0 0 0.24 0.24 {}
T {28 MIM units, 19.82 x 19.82 um each} 415 1459 0 0 0.24 0.24 {}
