"""Reusable first-order analog settling and feedback estimates."""

import math
from decimal import Decimal


def tap_fraction(arms, drive, sense):
    """Unloaded V(sense)/V(drive) of a single resistor string.

    Pass each arm once as (terminal, terminal, positive resistance), after
    reducing verified parallel sections. The port pairs define the signs.
    Use the same units for every arm. Loaded and switched results need simulation.
    """
    high, low = drive
    plus, minus = sense
    if high == low or plus == minus or not all((high, low, plus, minus)):
        raise ValueError("Expected distinct terminals within each port pair")
    links = {}
    for a, b, value in arms:
        if not a or not b or a == b or not math.isfinite(value) or value <= 0:
            raise ValueError("Invalid resistor arm")
        links.setdefault(a, []).append((b, value))
        links.setdefault(b, []).append((a, value))
    positions = {high: 0}
    drops = []
    node = high
    while node != low:
        ends = links.pop(node, [])
        if len(ends) != 1:
            raise ValueError("Expected one unbranched path between drive ports")
        nxt, value = ends[0]
        links[nxt].remove((node, value))
        drops.append(value)
        positions[nxt] = len(drops)
        node = nxt
    if (links != {low: []} or plus not in positions or minus not in positions
            or not math.isfinite(sum(drops))):
        raise ValueError("Expected both taps on a single finite string")
    a, b = positions[plus], positions[minus]
    return (math.fsum(drops[a:b]) - math.fsum(drops[b:a])) / math.fsum(drops)

def miller_zero(gm_S, resistance_ohm, capacitance_F):
    """Estimate the feedforward zero of a series RC across an inverting stage.

    Use the driven transistor's positive small-signal gm at this bias. Parasitics,
    other paths and the loaded poles still need a return-ratio measurement.
    """
    if (not all(math.isfinite(v) for v in (gm_S, resistance_ohm, capacitance_F))
            or gm_S <= 0 or resistance_ohm < 0 or capacitance_F <= 0):
        raise ValueError("Expected positive gm and C and nonnegative series R in SI units")
    null = 1 / gm_S
    if math.isclose(resistance_ohm, null, rel_tol=1e-12):
        return dict(null_ohm=null, side=None, frequency_Hz=None)
    tau = (null-resistance_ohm)*capacitance_F
    return dict(null_ohm=null, side="RHP" if tau > 0 else "LHP", frequency_Hz=1/(2*math.pi*abs(tau)))


def divider_options(units, counts, rail_V, target_ohm):
    """Bracket a Thevenin target using series copies of one qualified unit.

    Each row supplies a distinct ID, effective ohms and optional unit area
    in um². Compare families separately to avoid discarding a viable option.
    Counts run from the high side to the low side. Resistances include ends.
    """
    if (len(counts) != 2 or any(type(v) is not int or v < 1 for v in counts)
            or not all(math.isfinite(x) and x > 0 for x in (rail_V, target_ohm))):
        raise ValueError("Need two positive counts, a supply and a target impedance")
    high, low = counts
    n = high+low
    candidates = {}
    for key, ohm, area in units:
        if (not key or key in candidates or not math.isfinite(ohm) or ohm <= 0
                or (area is not None and not (math.isfinite(area) and area > 0))):
            raise ValueError("Need distinct units with positive R and known or omitted area")
        candidates[key] = dict(unit=key, counts=list(counts), unit_ohm=ohm,
                               rth_ohm=ohm*high*low/n, open_V=rail_V*low/n,
                               static_uW=1e6*rail_V**2/(n*ohm),
                               total_um2=None if area is None else n*area)
    if not candidates:
        raise ValueError("Supply effective resistor unit measurements")
    values = {r["rth_ohm"] for r in candidates.values()}
    keep = {max((r for r in values if r <= target_ohm), default=None),
            min((r for r in values if r >= target_ohm), default=None)}
    return sorted((r for r in candidates.values() if r["rth_ohm"] in keep), key=lambda r: r["rth_ohm"])


def matched_units(target_um, ratios, legal_units):
    """Bracket a unit width with characterized (finger width in um, nf) pairs.

    Supply legal alternatives for one device family, length and bias. Keep
    equal-width alternatives distinct so diffusion, drive and mismatch can be
    compared. Counts specify identical units per branch, independent of how
    the PDK implements arrays or multipliers.
    """
    if (not math.isfinite(target_um) or target_um <= 0 or not ratios
            or any(type(n) is not int or n < 1 for n in ratios)):
        raise ValueError("Use a positive target and integer unit counts")
    choices = {}
    for fw, nf in legal_units:
        if type(nf) is not int or nf < 1 or not math.isfinite(fw) or fw <= 0:
            raise ValueError("Supply positive finger widths and integral finger counts")
        # Group equal nominal widths, including 3 * 0.1 and 1 * 0.3.
        width = Decimal(str(fw))*nf
        choices.setdefault(width, set()).add((fw, nf))
    if not choices:
        raise ValueError("Supply qualified PDK unit geometries")
    target = Decimal(str(target_um))
    lower = max((w for w in choices if w <= target), default=None)
    upper = min((w for w in choices if w >= target), default=None)
    return [dict(finger_um=fw, nf=nf, unit_um=float(w), counts=list(ratios),
                 branch_um=[float(n*w) for n in ratios], total_um=float(sum(ratios)*w))
            for w in sorted({lower, upper}-{None}) for fw, nf in sorted(choices[w])]


def feedthrough_budget(load_fF, direct_fF, cross_fF, step_V, error_V):
    """Symmetric floating pair, pure differential aggressor, fixed coupling sum.

    load_fF excludes the two explicit paths on each side. step_V is the
    differential change during hold. Omitted paths and switch charge require
    separate measurements. The bound is on direct minus cross at that sum.
    """
    if (not all(map(math.isfinite, (load_fF, direct_fF, cross_fF, step_V, error_V)))
            or min(direct_fF, cross_fF) < 0 or min(load_fF, error_V) <= 0 or step_V == 0):
        raise ValueError("Check load, couplings, differential step and voltage allocation")
    total = load_fF+direct_fF+cross_fF
    return dict(total_fF=total, differential_V=step_V*(direct_fF-cross_fF)/total,
                allowed_imbalance_fF=error_V*total/abs(step_V))


def capacitive_tree(root, plates, bridges):
    """Reduce floating nodes from the leaves, then propagate voltage weights.

    plates maps each capacitor to (floating node, total fF). Its other plate is
    driven or fixed. bridges holds (node, node, total fF) between floating nodes.
    A fixed plate still loads the network. Include parallel multiplicity once.
    """
    links, local = {}, {}
    for node, value in plates.values():
        if not node or not math.isfinite(value) or value <= 0:
            raise ValueError("Expected a positive plate capacitance")
        local[node] = local.get(node, 0.)+value
    for a, b, value in bridges:
        if not a or not b or a == b or not math.isfinite(value) or value <= 0:
            raise ValueError("Invalid bridge")
        links.setdefault(a, []).append((b, value))
        links.setdefault(b, []).append((a, value))
    order, parent = [root], {root: None}
    for node in order:
        for child, cap in links.get(node, []):
            if parent[node] and child == parent[node][0]:
                continue
            if child in parent:
                raise ValueError("Bridge network contains a loop or parallel link")
            parent[child] = node, cap
            order.append(child)
    if set(parent) != set(local) | set(links):
        raise ValueError("Disconnected capacitor network")
    gain = {root: 1.}
    for node in reversed(order[1:]):
        p, cap = parent[node]
        if node not in local:
            raise ValueError("Unloaded bridge")
        gain[node] = cap/(cap+local[node])
        local[p] = local.get(p, 0.)+local[node]*gain[node]
    for node in order[1:]:
        gain[node] *= gain[parent[node][0]]
    weights = {k: cap*gain[node]/local[root] for k, (node, cap) in plates.items()}
    return dict(input_fF=local[root], coupling=gain, weights=weights)


def e_folds(initial_error, final_error):
    """Number of time constants between two positive error magnitudes."""
    if not (math.isfinite(initial_error) and math.isfinite(final_error) and 0 < final_error < initial_error):
        raise ValueError("The final error must be positive and smaller than the initial error")
    return math.log(initial_error / final_error)


def charge_and_settle(capacitance_fF, target_V, current_uA, gm_uS, final_fraction=0.01):
    """Estimate charge time and a one-pole tail in nanoseconds."""
    if any(not math.isfinite(x) or x <= 0 for x in (capacitance_fF, target_V, current_uA, gm_uS)):
        raise ValueError("Capacitance, target voltage, current and gm must be finite and positive")
    charge = capacitance_fF * target_V / current_uA
    settling = e_folds(1.0, final_fraction) * capacitance_fF / gm_uS
    return dict(charge_ns=charge, linear_settling_ns=settling, estimated_ns=charge+settling)


def feedback_floor(step_V, error_V, track_ns, dc_excursion_V):
    """Whole-budget floors for a one-pole closed loop and a finite DC loop gain."""
    if not math.isfinite(track_ns) or track_ns <= 0:
        raise ValueError("Track time must be finite and positive")
    tau = track_ns / e_folds(step_V, error_V)
    dc_folds = e_folds(dc_excursion_V, error_V)
    gain = math.expm1(dc_folds)
    return dict(tau_max_ns=tau, one_pole_bandwidth_MHz=1000/(2*math.pi*tau), dc_loop_gain_min=gain,
                dc_loop_gain_min_dB=20*math.log10(gain))
