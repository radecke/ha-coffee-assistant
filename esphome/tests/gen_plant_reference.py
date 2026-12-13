"""Reference trace of the plant model for the native controller test.

The native test (test_pump_logic.cpp) ports ``Machine`` of
``tests/sim/pressure_sim.py`` (the integration's closed-loop simulation) to C++.
To keep the two from drifting, this script runs the Python ``Machine`` without
noise on fixed command schedules and writes the pressure and the volume every
50 ms to ``plant_reference.txt``; the native test replays the same schedules in
its port and requires the traces to agree to 1e-6.
``tests/test_esphome_pump_ids.py`` regenerates the trace and compares it with
the committed file, so a change to the Python model that is not carried over
fails a test.

    python3 esphome/tests/gen_plant_reference.py > esphome/tests/plant_reference.txt
"""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests" / "sim"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

import pressure_sim  # noqa: E402

# name: (resistance, dead time, fill, commands (at, percent), seconds[, seal])
SCENARIOS = {
    "S1": (6.0, 0.2, 15.0, [(0.0, 40.0), (1.0, 80.0), (3.0, 30.0), (5.0, 100.0)], 7.0),
    "S2": (9.0, 0.0, None, [(0.0, 25.0), (2.0, 60.0)], 4.0),
    "S3": (3.5, 0.1, 5.0, [(0.0, 100.0), (1.5, 10.0), (2.5, 70.0)], 4.0),
    # The puck that seals gradually (``pressure_sim.SEAL``), the default of the closed-loop runs.
    "S4": (6.0, 0.3, None, [(0.0, 100.0), (4.0, 40.0), (7.0, 100.0)], 10.0, True),
}
STEP = 0.05


def trace() -> str:
    lines = []
    for name, (r, dead, fill, cmds, seconds, *rest) in SCENARIOS.items():
        m = pressure_sim.Machine(
            r, dead, 1, fill=fill, noise=0.0, ripple=0.0, seal=pressure_sim.SEAL if rest else None
        )
        for at, pct in cmds:
            m.command(at, pct)
        k = 1
        while k * STEP <= seconds + 1e-9:
            m.advance(k * STEP)
            lines.append(f"{name} {k * STEP:.2f} {m.p:.9f} {m.volume:.9f}")
            k += 1
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(trace())
