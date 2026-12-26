"""Choose a physical code per die from one calibration condition and preserve the die identities."""
import math


def paired_transfer(samples):
    """Fit y = gain*x + offset to centred ±x pairs, one observation per input.

    Use signed stimuli in the same units as the observations. A pure offset
    cancels in the odd component, even when the gain estimate is imperfect.
    Keep the validation set out of samples. Quantisation limits resolution.
    """
    points = {}
    for x, y in samples:
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
               for v in (x, y)) or not x or x in points:
            raise ValueError("Use distinct, nonzero, finite signed inputs and finite outputs")
        points[x] = y
    positive = sorted(x for x in points if x > 0)
    if len(positive) < 2 or any(-x not in points for x in points):
        raise ValueError("Need both signs at two or more amplitudes")
    odd = [(points[x]-points[-x])/2 for x in positive]
    even = [(points[x]+points[-x])/2 for x in positive]
    gain = math.fsum(x*y for x, y in zip(positive, odd))/math.fsum(x*x for x in positive)
    offset = math.fsum(even)/len(even)
    return dict(gain=gain, offset=offset,
                max_odd_residual=max(abs(y-gain*x) for x, y in zip(positive, odd)),
                max_even_residual=max(abs(y-offset) for y in even))


def select_codes(errors,bits):
    """errors[code][draw_id] is a signed measured error at the same calibration point."""
    if type(bits) is not int or bits<1 or not errors or any(type(c) is not int for c in errors):
        raise ValueError("A complete physical code sweep with integer codes is required")
    count = len(errors)
    if bits!=count.bit_length()-1 or count & (count-1) or set(errors)!=set(range(count)):
        raise ValueError("Calibration requires one measurement for each physical code")
    ids = set(errors[0])
    if not ids or any(set(rows)!=ids for rows in errors.values()):
        raise ValueError("Every code must measure the same identified draws")
    if any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x)
           for rows in errors.values() for x in rows.values()):
        raise ValueError("Expected finite signed measurements for every die and code")
    return {draw:min(errors,key=lambda code:(abs(errors[code][draw]),code)) for draw in sorted(ids)}


def held_measurements(frozen,observed):
    """Read only the previously chosen code for each draw at a different operating condition."""
    if not frozen or any(c not in observed for c in frozen.values()):
        raise ValueError("Missing evidence for a frozen code")
    if any(set(observed[c])!=set(frozen) for c in set(frozen.values())):
        raise ValueError("Validation evidence belongs to different physical draws")
    return {draw:observed[code][draw] for draw,code in frozen.items()}
