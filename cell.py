"""snp2le's result as a circuitRF cell: a structure's template with its values set, or a netlist circuitRF draws."""

from __future__ import annotations

import copy
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")
NOTE = "Fitted macromodel: its elements are not parts of the device"

#: The nets a template names by role, each found from an element of the fit: (element, which of its nodes).
ROLES = {"inductor-ct": {"end1": ("Cs", 0), "end2": ("Cs", 1), "tap": ("Rct", 1)}}


def name_from(text: str, fallback: str) -> str:
    """``text`` as a cell name a netlist can hold: letters, digits and _, not starting with a digit."""
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")
    return ("x" + name if name[:1].isdigit() else name) or fallback


def engineering(value: float, unit: str, digits: int):
    """A value as text and its unit with the prefix that suits it: 5.36e-10 H is ``536`` and ``pH``."""
    for scale, prefix in ((1e6, "M"), (1e3, "k"), (1.0, ""), (1e-3, "m"), (1e-6, "u"), (1e-9, "n"), (1e-12, "p"), (1e-15, "f")):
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


# ── templates ────────────────────────────────────────────────────────────────────


def _template(fit: dict):
    """The template drawn with exactly this fit's elements, or None: such a fit is drawn from its netlist."""
    if not fit["physical"] or not fit["structure"]:
        return None
    wanted = set(_elements(fit))
    for file in sorted(os.listdir(TEMPLATES)):
        stem, ext = os.path.splitext(file)
        if ext != ".csch" or not (stem == fit["structure"] or stem.startswith(fit["structure"] + "_")):
            continue
        with open(os.path.join(TEMPLATES, file), encoding="utf-8") as f:
            sheet = json.load(f)
        if {p["Name"] for v in _parts(sheet, "Var") for p in v["Parameters"]} == wanted:
            return sheet
    return None


def _parts(sheet: dict, symbol: str) -> list:
    return [c for c in sheet["Components"] if c["Symbol"] == symbol]


def _set(part: dict, name: str, text: str) -> None:
    next(p for p in part["Parameters"] if p["Name"] == name)["Expression"] = text


def schematic(fit: dict, reference: bool):
    """The structure's own drawing with this fit's values, as ``.csch`` text, or None when no template fits."""
    sheet = _template(fit)
    if sheet is None:
        return None
    values = _elements(fit)
    for var in _parts(sheet, "Var"):
        for p in var["Parameters"]:
            p["Expression"], p["Unit"] = values[p["Name"]]
            p["Dimension"] = {"m": "Resistance", "H": "Inductance", "F": "Capacitance"}.get(p["Unit"][-1:], "None")

    pins = _parts(sheet, "Pin")
    get = lambda pin, name: next(p["Expression"] for p in pin["Parameters"] if p["Name"] == name)
    roles = ROLES.get(fit["structure"], {})
    element = {e["name"]: e for e in fit["elements"]}
    for pin in pins:                          # a port named by role takes the number of the file's port it is
        role = roles.get(get(pin, "Name"))
        port = element[role[0]]["nodes"][role[1]] if role else fit["ports"][int(get(pin, "Num")) - 1]
        _set(pin, "Num", str(fit["ports"].index(port) + 1))

    if reference:
        _reference_pin(sheet, pins, len(fit["ports"]) + 1)
    return json.dumps(sheet, indent=2)


def _reference_pin(sheet: dict, pins: list, number: int) -> None:
    """The template's grounds onto a net of their own, with a Pin on it: the cell's reference, not global ground."""
    grounds = _parts(sheet, "Ground")
    sheet["Components"] = [c for c in sheet["Components"] if c["Symbol"] != "Ground"]
    label = lambda x, y: sheet["NetLabels"].append({"X": x, "Y": y, "Name": "ref"})
    for g in grounds:
        label(g["X"], g["Y"])
    pin = copy.deepcopy(pins[0])
    x = min(c["X"] for c in sheet["Components"])
    y = max([c["Y"] for c in sheet["Components"]] + [g["Y"] for g in grounds]) + 600
    pin.update(InstanceName="PIN%d" % number, X=x, Y=y, Rotation="R0", MirrorX=False)
    pin.pop("LabelOffsets", None)
    _set(pin, "Num", str(number))
    _set(pin, "Name", "ref")
    sheet["Components"].append(pin)
    label(x + 100, y)                         # a Pin's connection is 100 to its right, unrotated
