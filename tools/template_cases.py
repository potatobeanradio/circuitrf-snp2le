"""Writes one fit of every shape a structure can have, twice: ``<case>.csch``, the plugin's drawing of it, and ``<case>.cnl``,
the plugin's netlist of it. A fit no drawing covers has only its netlist. circuitRF's tests compare the two.

    python3 tools/template_cases.py <out folder>        (in a Python with snp2le)

The circuits are snp2le's own. ``<case>-ref`` is the same fit in a cell with a reference pin; ``branchline-stand-in`` is a
lossless coupler drawn from ``branchline.csch``, as it is where the lossless drawing is missing.
"""

import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import skrf
from snp2le.core import mna
from snp2le.core.ir import CircuitIR, Element
from snp2le.core.structures import get_structure, inductor_fit

import cell
import snp2le_api
import template

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)


def measured(ports, *elements, couplings=()):
    """A file's worth of S-parameters, of a circuit given as (name, node, node, value)."""
    ir = CircuitIR(ports=["p%d" % (i + 1) for i in range(ports)], physical=True, couplings=list(couplings))
    for name, a, b, value in elements:
        ir.add(Element(name[0], name, (a, b), value))
    f = np.linspace(1e9, 20e9, 39)
    return skrf.Network(f=f, f_unit="hz", s=mna.rlc_sparams(ir, f), z0=50.0)


COIL = measured(2, ("L1", "p1", "m", 0.9e-9), ("R1", "m", "p2", 2.1), ("C1", "p1", "s", 22e-15), ("R2", "s", "0", 240.0),
                ("C2", "p2", "t", 25e-15), ("R3", "t", "0", 210.0), ("C3", "p1", "p2", 4e-15))
PLATES = measured(2, ("C1", "p1", "m", 0.8e-12), ("L1", "m", "n", 12e-12), ("R1", "n", "p2", 0.4), ("C2", "p1", "0", 21e-15), ("C3", "p2", "0", 21e-15))
DIVIDER = measured(3, ("L1", "p1", "p2", 1.1e-9), ("L2", "p1", "p3", 1.1e-9), ("C1", "p1", "0", 0.4e-12), ("C2", "p2", "0", 0.2e-12), ("C3", "p3", "0", 0.2e-12))
WINDINGS = measured(4, ("R1", "p1", "a", 1.5), ("L1", "a", "p2", 1.2e-9), ("R2", "p3", "b", 1.8), ("L2", "b", "p4", 0.9e-9), couplings=[("L1", "L2", 0.7)])
RING = measured(4, *(("L%d" % i, a, "n%d" % i, 1e-9) for i, (a, _) in enumerate((("p1", "p2"), ("p4", "p3"), ("p1", "p4"), ("p2", "p3")))),
                *(("R%d" % i, "n%d" % i, b, 2.0) for i, b in enumerate(("p2", "p3", "p4", "p3"))), *(("C%d" % i, "p%d" % i, "0", 0.3e-12) for i in (1, 2, 3, 4)))

VALUES = dict(Rs=1.3, Ls=0.8e-9, Rskin1=2.2, Lskin1=0.11e-9, Rskin2=3.1, Lskin2=0.05e-9, Cs=6e-15, Cox1=31e-15, Rsi1=310.0, Csi1=12e-15,
              Cox2=34e-15, Rsi2=280.0, Csi2=14e-15, Rsub12=900.0, Csub12=3e-15, k=0.42, Rct=0.7, Coxct=44e-15, Rsict=250.0, Csict=16e-15)
HALVES = {name + half: value * (1.0 if half == "_h1" else 1.1) for name, value in VALUES.items() for half in ("_h1", "_h2")}


def wideband(key, skins, coupling=False, segments=1, order=(0, 1, 2)):
    """What snp2le builds for a fit it could report, with the sections it could have found."""
    return get_structure(key)._build_ir(SimpleNamespace(values={**VALUES, **HALVES}, num_skin=skins, coupling=coupling, segments=segments,
                                                        port_order=order, f_fit=(1e9, 20e9), basic=False))


def extracted(key, net, **options):
    return get_structure(key).extract(net, 8e9, **options)[0]


def write(case, key, ir, reference=False):
    fit = dict(snp2le_api._circuit(ir), structure=key, version="(a test)")
    sheet = cell.schematic(fit, reference)
    if sheet:
        with open(os.path.join(OUT, case + ".csch"), "w", encoding="utf-8") as f:
            f.write(sheet)
    with open(os.path.join(OUT, case + ".cnl"), "w", encoding="utf-8") as f:
        f.write(cell.netlist(fit, "model", reference))


assert len(inductor_fit.PARAM_NAMES) == 15       # the values above are all of a wideband fit's
write("inductor-pi", "inductor-pi", extracted("inductor-pi", COIL))
write("mim-cap", "mim-cap", extracted("mim-cap", PLATES))
write("wilkinson", "wilkinson", extracted("wilkinson", DIVIDER))
write("balun", "balun", extracted("balun", WINDINGS))
for stages in (1, 2, 3):
    write("tline-rlgc-%d" % stages, "tline-rlgc", extracted("tline-rlgc", COIL, n_segments=stages))
for isolated in (True, False):
    case = "" if isolated else "-open"
    write("wilkinson-inphase" + case, "wilkinson-inphase", extracted("wilkinson-inphase", DIVIDER, iso_r=isolated))
    write("branchline" + ("" if isolated else "-lossless"), "branchline", extracted("branchline", RING, iso_r=isolated))
arms = get_structure("branchline")._build_ir
write("branchline-series-loss", "branchline", arms(0.7e-9, 1e-9, 1.1, 0.0, 0.3e-12))
write("branchline-shunt-loss", "branchline", arms(0.7e-9, 1e-9, 0.0, 1.2, 0.3e-12))
for skins in (1, 2):
    for coupling in (True, False):
        write("inductor-wideband-%d%s" % (skins, "" if coupling else "-apart"), "inductor-wideband", wideband("inductor-wideband", skins, coupling))
    for tap, order in ((3, (0, 1, 2)), (1, (2, 1, 0))):
        write("inductor-ct-%d-tap%d" % (skins, tap), "inductor-ct", wideband("inductor-ct", skins, order=order))
write("inductor-wideband-1-ref", "inductor-wideband", wideband("inductor-wideband", 1), reference=True)
write("tline-rlgc-1-ref", "tline-rlgc", extracted("tline-rlgc", COIL, n_segments=1), reference=True)
write("inductor-wideband-segments", "inductor-wideband", wideband("inductor-wideband", 2, True, segments=2))
write("inductor-ct-segments", "inductor-ct", wideband("inductor-ct", 2, segments=2))

with tempfile.TemporaryDirectory() as folder:
    template.TEMPLATES = shutil.copytree(template.TEMPLATES, os.path.join(folder, "templates"))
    os.remove(os.path.join(template.TEMPLATES, "branchline_lossless.csch"))
    write("branchline-stand-in", "branchline", extracted("branchline", RING, iso_r=False))
