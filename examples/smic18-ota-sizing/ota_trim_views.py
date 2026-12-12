"""Physical four-bit source degeneration for the fully differential input pair."""
from ota_views import TOP, BOTTOM


CODE_PINS = (("T0",.5),("T1",1.5),("T2",2.375),("T3",3.5))
EXTRA_MOS = tuple("XDUT.XI."+prefix+str(bit) for prefix in ("MSWP","MSWN","MIVP","MIVN") for bit in range(4))


def effective_cdf_source(lib,cell):
    # Default-valued parameters can be absent from the OA instance property list.
    return '''procedure(fdReadTrimCDF() let((cv port vals cf ww ll)
      cv=dbOpenCellViewByType("%s" "%s" "schematic" "" "r")
      unless(cv error("Cannot reopen saved input stage for effective CDF"))
      foreach(ii cv~>instances
        when(member(ii~>cellName '("n18" "p18" "n18_ckt" "p18_ckt"))
          cf=cdfGetInstCDF(ii) ww=cdfFindParamByName(cf "w") ll=cdfFindParamByName(cf "l")
          unless(ww && ll error("Cannot read effective MOS dimensions"))
          vals=cons(list(ii~>name ii~>cellName ww~>value ll~>value) vals)))
      port=outfile("trim-effective-cdf.json") fprintf(port "%%s" cmpJson(vals))
      close(port) dbClose(cv) t))''' % (lib,cell)


def bit_gain(code,bit):
    if type(code) is not int or not 0<=code<16 or type(bit) is not int or not 0<=bit<4:
        raise ValueError("Expected a four-bit word and a bit from zero to three")
    return str((code>>bit)&1)


def inverter(d,bit,x,y,trim):
    gate,bar = "T"+str(bit),"TB"+str(bit)
    for kind,center,supply in (("p",y+1,"VDD"),("n",y-1,"VSS")):
        d.mos("MIV"+kind.upper()+str(bit),kind,x,center,-1,(bar,gate,supply,supply),
              None,geometry=(trim["inverter_"+kind+"_um"],trim["length_um"]))
    d.stub((x,y+1.1875),TOP,"VDD",.625)
    d.stub((x,y-1.1875),BOTTOM,"VSS",.625)
    d.wire((x,y+.8125),(x,y),(x,y-.8125))
    d.stub((x,y),(1,0),bar,1.125)
    d.wire((x-.25,y+1),(x-1,y+1),(x-1,y),(x-1,y-1),(x-.25,y-1))
    d.port(gate,x-2,y,"R0")
    d.wire((x-2,y),(x-1,y),net=gate,label=(x-1.75,y))


def source_bank(d):
    trim = d.sizes["source_trim"]
    if len(trim["ohms"])!=len(CODE_PINS) or any(r<=0 for r in trim["ohms"]):
        raise ValueError("Expected four positive physical resistor targets")
    for side,x,sign in (("P",4,-1),("N",12,1)):
        previous_y = 3.5625
        for bit,resistance in enumerate(trim["ohms"]):
            y = 2.125-2*bit
            upper = "S"+side+str(bit)
            lower = "S"+side+str(bit+1) if bit<3 else "TAIL"
            gate = ("T" if side=="P" else "TB")+str(bit)
            sw = x+sign*2.25
            d.resistor("RS"+side+str(bit),(x,y),upper,lower,resistance,label_x=x+.15 if side=="P" else x-1.875)
            d.mos("MSW"+side+str(bit),"n",sw,y-.1875,sign,(upper,gate,lower,"VSS"),
                  None,geometry=(trim["switch_um"],trim["length_um"]))
            d.wire((x,previous_y),(x,y+.5),(x,y))
            d.wire((x,y+.5),(sw,y+.5),(sw,y),net=upper,label=(x+sign*1.125,y+.5))
            d.wire((x,y-.375),(x,y-.875))
            d.wire((x,y-.875),(sw,y-.875),(sw,y-.375))
            d.stub((sw+sign*.25,y-.1875),(sign,0),gate,.875)
            previous_y = y-.875
    for bit in range(len(CODE_PINS)):
        inverter(d,bit,22+5.5*(bit%2),4-5*(bit//2),trim)
    d.text(19.5,7.125,"Complementary switch controls",.2)
    d.text(19.5,6.625,"High T bypasses the P resistor; low T bypasses the N resistor.",.12)
    return previous_y


def trim_ports(pins):
    """Keep the electrical order. Group digital lines between analog bias and ground."""
    result = dict(pins)
    for name in ("OUTP", "OUTN", "XP", "XN", "VDD", "VSS", "BN"):
        if name in pins:
            direction, (_, y), axis = pins[name]
            x = {"VDD": 2.75, "VSS": 4.625, "BN": 1.625}.get(name, 5.5)
            result[name] = direction, (x, y), axis
    for bit, (name, _) in enumerate(CODE_PINS):
        result[name] = "input", (2.375+.5*bit, 0), BOTTOM
    return result


def input_with_trim(d):
    """One bit per row. The P path takes Ti, the N path takes the local inverter output."""
    trim = d.sizes["source_trim"]
    if len(trim["ohms"]) != len(CODE_PINS) or any(r <= 0 for r in trim["ohms"]):
        raise ValueError("Expected four positive physical resistor targets")
    d.wire_label_size = .14375
    center, left, right = 9.25, 5.25, 13.25
    for suffix, x, sign, edge in (("P", left, -1, 1.875), ("N", right, 1, 16.625)):
        inp, node = "IN"+suffix, "X"+suffix
        d.mos("MIN"+suffix, "n", x, 10.75, sign, (node, inp, "S"+suffix+"0", "VSS"), "input", "input_pair", caption_size=.15)
        d.mos("ML"+suffix, "p", x, 13, -sign, (node, "PG", "VDD", "VDD"), "load", caption_size=.15)
        d.wire((x, 10.9375), (x, 11.875), (x, 12.8125))
        d.port(node, edge, 11.875, "R180" if sign < 0 else "R0")
        d.port(inp, edge, 10.75, "R0" if sign < 0 else "R180")
        for net, y, end in ((node, 11.875, x), (inp, 10.75, x+.25*sign)):
            d.wire((end, y), (edge, y), net=net, label=(edge-.625*sign, y),
                   justify="lowerLeft" if sign < 0 else "lowerRight")
    d.wire((left+.25, 13), (center, 13), (right-.25, 13))
    d.port("PG", center, 12.0625, "R90")
    d.wire((center, 12.0625), (center, 13), net="PG", label=(center, 12.375))
    d.wire((left, 13.1875), (left, 13.875), (center, 13.875), (right, 13.875), (right, 13.1875))
    d.port("VDD", center, 14.5625, "R90")
    d.wire((center, 13.875), (center, 14.5625))

    # Keep SI device order stable across the whole bank, including statistical variants.
    levels = [9.25-2.5*bit for bit in range(4)]
    for suffix, x, sign in (("P", left, -1), ("N", right, 1)):
        switch = x+sign*2.5
        previous = 10.5625
        for bit, (y, resistance) in enumerate(zip(levels, trim["ohms"])):
            stem = suffix+str(bit)
            upper = "S"+stem
            lower = "S"+suffix+str(bit+1) if bit < 3 else "TAIL"
            control = ("T" if sign < 0 else "TB")+str(bit)
            d.resistor("RS"+stem, (x, y+.1875), upper, lower, resistance,
                       label_x=x+.875 if sign < 0 else x-3.125, label_size=.15)
            d.mos("MSW"+stem, "n", switch, y, sign, (upper, control, lower, "VSS"), None,
                  geometry=(trim["switch_um"], trim["length_um"]), caption_size=.1375)
            d.wire((x, previous), (x, y+.75), (x, y+.1875))
            d.wire((x, y+.75), (switch, y+.75), (switch, y+.1875),
                   net=upper, label=(x+sign*1.5, y+.75))
            d.wire((x, y-.1875), (x, y-.75))
            d.wire((x, y-.75), (switch, y-.75), (switch, y-.1875))
            previous = y-.75
            if sign < 0:
                d.port(control, .375, y, "R0")
                d.wire((.375, y), (switch-.25, y), net=control, label=(1, y))
            else:
                d.wire((switch+.25, y), (19.75, y), net=control, label=(17.375, y))

    for bit, y in enumerate(levels):
        x = 19.75
        gate, bar = "T"+str(bit), "TB"+str(bit)
        for kind, offset, supply in (("p", .5625, "VDD"), ("n", -.5625, "VSS")):
            d.mos("MIV"+kind.upper()+str(bit), kind, x, y+offset, 1, (bar, gate, supply, supply),
                  None, geometry=(trim["inverter_"+kind+"_um"], trim["length_um"]), caption_size=None)
        d.stub((x, y+.75), TOP, "VDD", .25)
        d.stub((x, y-.75), BOTTOM, "VSS", .25)
        d.wire((x, y+.375), (x, y), (x, y-.375))
        d.wire((x+.25, y+.5625), (x+1, y+.5625), (x+1, y), (x+1, y-.5625), (x+.25, y-.5625))
        d.stub((x+1, y), (1, 0), gate, .625)

    d.wire((left, 1), (left, .25), (center, .25), (right, .25), (right, 1), net="TAIL", label=(7.75, .25))
    d.mos("MTAIL", "n", center, -.8125, -1, ("TAIL", "BN", "VSS", "VSS"), "tail", caption_size=.15)
    d.wire((center, .25), (center, -.625))
    d.port("BN", 6.25, -.8125, "R0")
    d.wire((6.25, -.8125), (center-.25, -.8125), net="BN", label=(6.75, -.8125))
    d.port("VSS", center, -1.75, "R270")
    d.wire((center, -1), (center, -1.75), net="VSS", label=(center, -1.5))

    d.text(.375, 14.375, "Four-bit input trim", .2125)
    d.text(.375, 13.875, "MOS W/L in um", .1375)
    d.text(17.375, 14.375, "Complementary drive", .1875)
    d.text(17.375, 13.75, "Ti high   bypass RSPi", .15)
    d.text(17.375, 13.25, "Ti low    bypass RSNi", .15)
    d.text(17.375, 12.5, "T0 is the LSB.", .14375)
    d.text(17.375, 11.875, "Inverter W/L", .15625)
    for i, kind in enumerate(("p", "n")):
        d.text(17.375, 11.4375-.4375*i, "{}MOS    {:g}/{:g}".format(
            kind.upper(), trim["inverter_"+kind+"_um"], trim["length_um"]), .14375)


def bench_trim(d, x0, y0):
    """Fan four adjacent DUT inputs out to the actual supply-referenced VCVS sources."""
    code = d.sizes["source_trim"]["code"]
    for bit, ((gate, _), x, level) in enumerate(zip(CODE_PINS, (7.5, 9.125, 11, 13), (2.375, 0, 1.9375, 2.375))):
        gain = bit_gain(code, bit)
        name = "EB"+str(bit)
        y = 1.375
        d.device(name, "analogLib", "vcvs", (x, y), "R0",
                 {"PLUS": gate, "MINUS": "gnd!", "NC+": "VDD", "NC-": "gnd!"}, {"egain": gain})
        pin_x, pin_y = d.interface[d.instances["XDUT"]["cell"]][gate][1]
        pin_x, pin_y = x0+pin_x, y0+pin_y
        bends = [] if pin_x == x else [(pin_x, level), (x, level)]
        d.wire((pin_x, pin_y), *bends, (x, y), net=gate, label=(x, y+.3125))
        d.stub((x, y-.375), BOTTOM, "gnd!", .375)
        d.stub((x-.125, y-.125), (-1, 0), "VDD", .375)
        d.wire((x-.125, y-.25), (x-.5, y-.25), net="gnd!", label=(x-.5, y-.25), justify="upperRight")
        d.text(x+.25, y-.5625, name+"  "+gain, .1125)
    d.text(7.125, .125, "Saved T3..T0 = {:04b}     1 = VDD     0 = GND".format(code), .125)
