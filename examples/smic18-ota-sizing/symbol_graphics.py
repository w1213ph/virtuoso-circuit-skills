"""Functional drawing and labels for the intact FDOTA terminal interfaces."""

from schematic import pt, q


def symbol_graphics(cell, interface):
    """Return presentation-only SKILL; pins and selection geometry belong to the caller."""
    ops = []

    def line(*points):
        path = " ".join(pt(*point) for point in points)
        ops.append(f'dbCreateLine(cv list("device" "drawing") list({path}))')

    def circle(x, y, radius):
        ops.append('dbCreateEllipse(cv list("device" "drawing") list({} {}))'.format(
            pt(x-radius,y-radius), pt(x+radius,y+radius)))

    def label(x, y, text, size, role="logical label", justify="centerCenter", kind="normalLabel"):
        ops.append('schCreateSymbolLabel(cv {} {} {} {} "R0" "roman" {} {})'.format(
            pt(x,y), q(role), q(text), q(justify), size, q(kind)))

    def triangle(base, tip, mid, height):
        line((base,mid-height),(base,mid+height),(tip,mid),(base,mid-height))

    def wedge(left, right, left_half_height, right_half_height, title, size):
        mid = 1.5
        line((left,mid-left_half_height),(left,mid+left_half_height),
             (right,mid+right_half_height),(right,mid-right_half_height),(left,mid-left_half_height))
        label((left+right)/2,mid,title,size)

    def sign(x, y, size=.040, positive=False):
        line((x-size,y),(x+size,y))
        if positive:
            line((x,y-size),(x,y+size))

    kind = cell.removeprefix("FDOTA18_")
    if kind in ("OTA", "OTA_STB"):
        # Separate differential rails remain visible through both stages.
        wedge(.68,1.60,.76,.64,"gm",.165)
        wedge(1.96,2.78,.71,.63,"Av",.157)
        for y in (2,1):
            line((0,y),(.68,y))
            line((1.60,y),(1.96,y))
            line((2.78,y),(4,y))
        label(2.87,2.46,"OTA",.169)
        line((2,3),(2,2.206))
        # The sensed average and reference enter separate signed inputs.
        circle(2.48,.55,.221)
        label(2.48,.55,"avg",.112)
        triangle(1.89,1.32,.54,.22)
        sign(1.84,.65)
        sign(1.84,.43,positive=True)
        label(1.64,.54,"CM",.080)
        line((2.259,.55),(2.105,.55),(2.105,.65),(1.89,.65))
        line((1,0),(1,.24),(2.10,.24),(2.10,.43),(1.89,.43))
        line((1.32,.54),(1.09,.54),(1.09,.793))
        line((2.87,1),(2.87,.65),(2.676,.65))
        line((3.03,2),(3.03,1.0625))
        line((3.03,.9375),(3.03,.45),(2.676,.45))
        for x,y in ((2.87,1),(3.03,2)):
            circle(x,y,.022)
        line((3,0),(3,.30))
        line((2.87,.30),(3.13,.30))
    elif kind == "CMFB":
        circle(.97,1.5,.59)
        label(.97,1.5,"avg",.153)
        for y in (2,1):
            line((0,y),(.656,y))
        triangle(1.82,3.43,1.5,.70)
        line((1.56,1.5),(1.68,1.5),(1.68,1.76),(1.82,1.76))
        line((.875,0),(.875,.49),(1.64,.49),(1.64,1.24),(1.82,1.24))
        sign(1.96,1.76,.07)
        sign(1.96,1.24,.07,positive=True)
        label(2.41,1.51,"err",.155)
        label(1.00,2.40,"CMFB",.155)
        line((3.43,1.5),(4,1.5))
        line((2,3),(2,2.122))
        line((1.875,0),(1.875,.824))
        line((3,0),(3,1.313))
    elif kind == "INPUT":
        wedge(.77,3.17,.79,.63,"gm",.205)
        for y in (2,1):
            line((0,y),(.77,y))
            line((3.17,y),(4,y))
        line((2,3),(2,2.208))
        for x,y in ((.875,.717),(1.875,.784),(3,.859)):
            line((x,0),(x,y))
    elif kind == "OUTPUT":
        wedge(.82,3.22,.80,.64,"Av",.205)
        for y in (2,1):
            line((0,y),(.82,y))
            line((3.22,y),(4,y))
        line((2,3),(2,2.221))
        line((1,0),(1,.712))
        line((3,0),(3,.845))
    elif kind == "BIAS":
        circle(2.50,1.50,.66)
        line((2,3),(2,1.931))
        line((3,0),(3,1.069))
        line((3.16,1.5),(4,1.5))
        line((2.50,1.79),(2.50,1.23))
        line((2.36,1.38),(2.50,1.23),(2.64,1.38))
        label(1.30,1.50,"Bias",.182)
    else:
        raise ValueError(f"Unknown FDOTA symbol {cell}")

    for name, (_, (x,y), axis) in interface.items():
        if axis[0]:
            offset = .19 if axis[0]<0 else -.19
            justify = "lowerLeft" if axis[0]<0 else "lowerRight"
            label_y = y-.15 if kind=="CMFB" and name=="OUTN" else y+.071
            label(x+offset,label_y,name,.101,"pin name",justify)
        elif name.startswith("T"):
            line((x,y),(x,.145))
            label(x+.055,.035,name,.086,"pin name","lowerLeft")
        else:
            label(x+.093,2.70 if axis[1]>0 else .11,name,.104,"pin name","lowerLeft")
    label(3.92,3.035,"[@instanceName]",.102,"instance label","lowerRight","NLPLabel")
    return ops
