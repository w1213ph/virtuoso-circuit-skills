"""Reusable first-order analog settling and feedback estimates."""

import math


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
