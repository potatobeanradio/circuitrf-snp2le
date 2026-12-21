"""snp2le's result as a circuitRF cell: a structure's template with its values set, or a netlist circuitRF draws."""

from __future__ import annotations

import re

import template

NOTE = "Fitted macromodel: its elements are not parts of the device"


def name_from(text: str, fallback: str) -> str:
    """``text`` as a cell name a netlist can hold: letters, digits and _, not starting with a digit."""
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")
    return ("x" + name if name[:1].isdigit() else name) or fallback


def engineering(value: float, unit: str, digits: int):
    """A value as text and its unit with the prefix that suits it: 5.36e-10 H is ``536`` and ``pH``.
    circuitRF reads no resistance prefix below milli, so a smaller one stays in ohms."""
    for scale, prefix in ((1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")):
        if unit == "Ohm" and scale < 1e-3:
            break
        if abs(value) >= scale:
            return "%.*g" % (digits, value / scale), prefix + unit
    return "%.*g" % (digits, value), unit


def _elements(fit: dict) -> dict:
    """The template's variables for this fit, each as its text and its unit: an element's value by its name, a coupling's k.
    Twelve digits, which no simulation tells from the value."""
    units = {"R": "Ohm", "L": "H", "C": "F"}
    values = {e["name"]: engineering(e["value"], units[e["kind"]], 12) for e in fit["elements"] if e["kind"] in units}
    values.update({"k_%s_%s" % (a, b): ("%.12g" % k, "") for a, b, k in fit["couplings"]})
    return values


def netlist(fit: dict, name: str, reference: bool) -> str:
    """The fit as one ``.cnl`` block called ``name``: its ports in the file's order and, with ``reference``, the
    reference pin last, which snp2le's ground becomes."""
    ground = "ref" if reference else "0"
    net = lambda n: ground if n == "0" else n
    at = lambda nodes: " ".join(net(n) for n in nodes)
    number = lambda v: repr(float(v))        # every digit: a rounded coefficient is another response
    physical = fit["physical"]
    out = ["; snp2le %s" % fit["version"],
           "define %s ( %s )" % (name, " ".join(fit["ports"] + ([ground] if reference else [])))]
    if physical:                              # values worth tuning by name, as a template has them
        out += [("  %s = %s %s" % (k, *v)).rstrip() for k, v in _elements(fit).items()]
    for e in fit["elements"]:
        value = e["name"] if physical else number(e["value"])
        nodes, kind = at(e["nodes"]), e["kind"]
        if kind in "RLC":
            out.append("  %s:%s  %s  %s=%s%s" % (kind, e["name"], nodes, kind, value, " Noise=off" if e["silent"] else ""))
        elif kind == "V":
            if e["value"] != 0:
                raise ValueError("snp2le wrote a source of %g V (%s), which a passive model has no use for." % (e["value"], e["name"]))
            out.append("  IProbe:%s  %s" % (e["name"], nodes))
        elif kind == "G":
            out.append("  VCCS:%s  %s %s  G=%s" % (e["name"], nodes, at(e["ctrl"]), value))
        elif kind == "E":
            out.append("  VCVS:%s  %s %s  E=%s" % (e["name"], nodes, at(e["ctrl"]), value))
        elif kind == "F":
            out.append('  CCCS:%s  %s  F=%s Probe="%s"' % (e["name"], nodes, value, e["ctrl"][0]))
        else:
            raise ValueError("snp2le wrote an element of kind %s (%s), which this plugin does not know." % (kind, e["name"]))
    for a, b, _ in fit["couplings"]:         # only a structure has them, so the names above are variables
        m = "k_%s_%s*sqrt(%s*%s)" % (a, b, a, b)
        out.append('  Mutual:K_%s_%s  Inductor1="%s" Inductor2="%s" M=%s' % (a, b, a, b, m))
    return "\n".join(out + ["end %s" % name]) + "\n"


def schematic(fit: dict, reference: bool):
    """The structure's own drawing with this fit's values, as ``.csch`` text, or None when no template covers it."""
    return template.schematic(fit, _elements(fit), reference)
