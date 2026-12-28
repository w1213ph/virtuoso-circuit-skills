"""Three explicit corners and solver settings for the SMIC18 mirror and loaded OTA examples."""
STATES = (("tt", 27, 1.8), ("ss", 85, 1.62), ("ff", -40, 1.8))


def model_header(site, state):
    return [
        "simulator lang=spectre",
        "global 0",
        'include "{}" section={}'.format(site["model_file"], state[0]),
        "simulator lang=spectre",
        "opt options temp={} reltol=1e-5 vabstol=1e-7 iabstol=1e-13".format(state[1]),
    ]
