"""Count changes in joint acceptance on the same physical mismatch draws."""


def compare_passes(before, after, *, include_keys=False):
    """Compare (verified draw or condition key, Boolean verdict) pairs, in any order.

    The default result contains only counts. Set include_keys to also get sorted
    gained_keys and lost_keys for the verdicts that changed.
    """
    def collect(rows):
        found = {}
        for identity, passed in rows:
            if not isinstance(identity, str) or not identity.strip():
                raise ValueError("Missing draw identity")
            if identity in found or type(passed) is not bool:
                raise ValueError("Expected a unique draw identity and an explicit Boolean verdict")
            found[identity] = passed
        return found

    original, candidate = collect(before), collect(after)
    if not original or original.keys() != candidate.keys():
        raise ValueError("The two candidates must cover the same nonempty set of actual draws")
    names = {(True, True): "kept_pass", (False, True): "gained_pass",
             (True, False): "lost_pass", (False, False): "both_failed"}
    keys_by_outcome = {name: [] for name in names.values()}
    for identity, prior in original.items():
        keys_by_outcome[names[prior, candidate[identity]]].append(identity)
    outcomes = {name: len(keys) for name, keys in keys_by_outcome.items()}
    if include_keys:
        outcomes["gained_keys"] = sorted(keys_by_outcome["gained_pass"])
        outcomes["lost_keys"] = sorted(keys_by_outcome["lost_pass"])
    return outcomes
