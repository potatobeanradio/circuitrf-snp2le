"""A structure's drawn schematic with a fit's values: which drawing, what the fit lacks taken out of it, and the rest set.
What a drawing must hold is ``templates/README.md``."""

from __future__ import annotations

import copy
import json
import os

from snp2le_api import Failed

TEMPLATES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")

#: The elements a structure can be without: a "series" group, whose parts stand in parallel, becomes one wire where its
#: first is; a "shunt" one, to ground or between two nets, is deleted.
OPTIONAL = {
    "inductor-wideband": {"series": [("Rskin2", "Lskin2")], "shunt": ["Rsub12", "Csub12"]},
    "inductor-ct": {"series": [("Rskin2_h1", "Lskin2_h1"), ("Rskin2_h2", "Lskin2_h2")]},
    "tline-rlgc": {"series": [("Ls2",), ("Rs2",)], "shunt": ["Csh2", "Rsh2"]},
    "wilkinson-inphase": {"shunt": ["Riso"]},
    "branchline": {"series": [("R0",), ("R1",), ("R2",), ("R3",)]},
}
#: An element only a fit with more segments or stages than its structure's drawing has.
BEYOND = {"inductor-wideband": "Ls_2", "inductor-ct": "Ls_h1_2", "tline-rlgc": "Ls3"}
#: A structure's variant and the element only it has. ``<key>_<variant>.csch`` wins for it, where there is one.
VARIANTS = {"branchline": ("lossless", "Rloop")}
#: An element that takes another's place in the drawing: (the fit's, the drawing's).
STAND_IN = {"branchline": ("Rloop", "R0")}
#: The Pins a drawing names by role, each found from an element of the fit: (element, which of its nodes).
ROLES = {"inductor-ct": {"end1": ("Cs", 0), "end2": ("Cs", 1), "tap": ("Rct", 1)}}

KINDS = {"Resistor": "R", "Inductor": "L", "Capacitor": "C"}


def schematic(fit: dict, values: dict, reference: bool):
    """The fit drawn, as ``.csch`` text, or None when no drawing covers it. ``values`` is every variable's text and unit.
    With ``reference`` the drawing's grounds become a Pin of their own, the last. Raises when drawing and fit disagree."""
    key, element = fit["structure"], {e["name"]: e for e in fit["elements"]}
    if not fit["physical"] or key is None or BEYOND.get(key) in element:
        return None
    variant, mark = VARIANTS.get(key, (None, None))
    files = [key + ".csch"] if mark not in element else ["%s_%s.csch" % (key, variant), key + ".csch"]
    path = next((p for p in (os.path.join(TEMPLATES, f) for f in files) if os.path.exists(p)), None)
    if path is None:
        return None
    with open(path, encoding="utf-8") as f:
        sheet = json.load(f)

    if key in STAND_IN and STAND_IN[key][0] in element:
        _rename(sheet, *reversed(STAND_IN[key]))
    _trim(sheet, OPTIONAL.get(key, {}), set(element))
    _agree(sheet, os.path.basename(path), element, values)

    for var in _parts(sheet, "Var"):
        for p in var["Parameters"]:
            p["Expression"], p["Unit"] = values[p["Name"]]
            p["Dimension"] = {"m": "Resistance", "H": "Inductance", "F": "Capacitance"}.get(p["Unit"][-1:], "None")
    for part in sheet["Components"]:
        if part["Symbol"] in KINDS and element[part["InstanceName"]]["silent"]:
            part["Parameters"] = [p for p in part["Parameters"] if p["Name"] != "Noise"] + [
                {"Name": "Noise", "Expression": "off", "Unit": "", "ShowOnSchematic": True, "Dimension": "None"}]

    pins = _parts(sheet, "Pin")
    for pin in pins:                          # a port named by role takes the number of the file's port it is
        role = ROLES.get(key, {}).get(_get(pin, "Name"))
        port = element[role[0]]["nodes"][role[1]] if role else fit["ports"][int(_get(pin, "Num")) - 1]
        _set(pin, "Num", str(fit["ports"].index(port) + 1))
    if reference:
        _reference_pin(sheet, pins, len(fit["ports"]) + 1)
    return json.dumps(sheet, indent=2)


# ── the sheet's parts ────────────────────────────────────────────────────────────


def _parts(sheet: dict, symbol: str) -> list:
    return [c for c in sheet["Components"] if c["Symbol"] == symbol]


def _get(part: dict, name: str):
    return next((p["Expression"] for p in part["Parameters"] if p["Name"] == name), None)


def _set(part: dict, name: str, text: str) -> None:
    next(p for p in part["Parameters"] if p["Name"] == name)["Expression"] = text


def _rename(sheet: dict, old: str, new: str) -> None:
    """The element ``old`` and its variable as ``new``."""
    for part in sheet["Components"]:
        if part["InstanceName"] == old:
            part["InstanceName"] = new
        for p in part["Parameters"]:
            if p["Expression"] == old:
                p["Expression"] = new
            if part["Symbol"] == "Var" and p["Name"] == old:
                p["Name"] = new


def _agree(sheet: dict, file: str, element: dict, values: dict) -> None:
    """Every element of the fit drawn once, by its name and with its variable, and nothing else: anything less would
    simulate as another circuit."""
    drawn = [c["InstanceName"] for c in sheet["Components"] if c["Symbol"] not in ("Var", "Ground", "Pin", "Mutual")]
    sound = {c["InstanceName"] for c in sheet["Components"] if (k := KINDS.get(c["Symbol"])) and _get(c, k) == c["InstanceName"]
             and k == element.get(c["InstanceName"], {}).get("kind")}
    couplings = ["k" + c["InstanceName"][1:] for c in _parts(sheet, "Mutual")]
    variables = [p["Name"] for v in _parts(sheet, "Var") for p in v["Parameters"]]
    extra = [n for n in dict.fromkeys(drawn + couplings + variables) if n not in values]
    lacking = [n for n in values if n not in (couplings if n.startswith("k_") else drawn) or n not in variables]
    wrong = [n for n in dict.fromkeys(drawn) if n not in extra and (n not in sound or drawn.count(n) > 1)]
    said = [text + ", ".join(names) for text, names in
            (("not in the fit: ", extra), ("not in the drawing: ", lacking), ("drawn wrong: ", wrong)) if names]
    if said:
        raise Failed("The template %s does not match the fit (%s)." % (file, "; ".join(said)))


# ── taking elements out ──────────────────────────────────────────────────────────


def _ends(part: dict) -> list:
    """Where a part of a template connects, as circuitRF places its symbol's pins."""
    local = {"Ground": [(0, 0)], "Pin": [(100, 0)]}.get(part["Symbol"], [(0, -200), (0, 200)] if part["Symbol"] in KINDS else [])
    out = []
    for x, y in local:
        x = -x if part.get("MirrorX") else x
        dx, dy = {"R90": (-y, x), "R180": (-x, -y), "R270": (y, -x)}.get(part["Rotation"], (x, y))
        out.append((part["X"] + dx, part["Y"] + dy))
    return out


def _trim(sheet: dict, optional: dict, wanted: set) -> None:
    """The drawing without its optional elements that are not ``wanted``, nor what then hangs loose."""
    series = [g for g in optional.get("series", []) if not wanted & set(g)]
    gone = {n for g in series for n in g} | set(optional.get("shunt", [])) - wanted
    part = {c["InstanceName"]: c for c in sheet["Components"]}
    if not gone & set(part):
        return
    for group in series:
        if group[0] in part:
            sheet["Wires"].append({"Points": [list(end) for end in _ends(part[group[0]])]})
    sheet["Components"] = [c for c in sheet["Components"] if c["InstanceName"] not in gone]
    for var in _parts(sheet, "Var"):
        var["Parameters"] = [p for p in var["Parameters"] if p["Name"] not in gone]
    wired = _prune(sheet)
    joined = [end for c in sheet["Components"] if c["Symbol"] != "Ground" for end in _ends(c)]
    sheet["Components"] = [c for c in sheet["Components"] if c["Symbol"] != "Ground" or _ends(c)[0] in wired or _ends(c)[0] in joined]


def _between(p, a, b) -> bool:
    """Whether ``p`` is on the segment a-b."""
    return (b[0] - a[0]) * (p[1] - a[1]) == (b[1] - a[1]) * (p[0] - a[0]) and \
        min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _anchor(label: dict, wires: list):
    """The point of its wire a net label belongs to."""
    a, b = wires[label["OwnerWireIndex"]][label["SegmentIndex"]:][:2]
    return tuple(p + (q - p) * label["AlongT"] for p, q in zip(a, b))


def _prune(sheet: dict) -> set:
    """Every wire cut back to where it still joins something. Returns the points the wires that are left join."""
    wires = [[tuple(p) for p in w["Points"]] for w in sheet["Wires"]]
    labels = [(n, _anchor(n, wires) if n.get("OwnerWireIndex") is not None else (n["X"], n["Y"])) for n in sheet["NetLabels"]]
    names = [n["Name"] for n, _ in labels]
    held = {end for c in sheet["Components"] for end in _ends(c)}
    held |= {at for n, at in labels if names.count(n["Name"]) > 1}         # a name on two wires is a connection
    points = held | {p for w in wires for p in w} | {(d["X"], d["Y"]) for d in sheet["Dots"]}

    paths = []                                # each wire as the points it passes through, in order
    for w in wires:
        path = w[:1]
        for a, b in zip(w, w[1:]):
            path += sorted((p for p in points if p != a and _between(p, a, b)), key=lambda p: abs(p[0] - a[0]) + abs(p[1] - a[1]))
        paths.append(path)
    edges = {frozenset(e) for path in paths for e in zip(path, path[1:]) if e[0] != e[1]}
    while True:
        ends = [p for e in edges for p in e]
        loose = {p for p in ends if ends.count(p) == 1} - held
        if not loose:
            break
        edges = {e for e in edges if not e & loose}

    left, kept = [], []                       # what is left of each wire, as wires, and which wire each was
    for i, (w, path) in enumerate(zip(wires, paths)):
        run = path[:1]
        for a, b in zip(path, path[1:]):
            if frozenset((a, b)) in edges or a == b:
                run.append(b)
                continue
            left.append(run)
            run = [b]
        left.append(run)
        for j in range(len(kept), len(left)):
            kept.append(i)
            left[j] = [p for k, p in enumerate(left[j]) if k in (0, len(left[j]) - 1) or p in w]
    pieces = [(i, run) for i, run in zip(kept, left) if len(run) > 1]
    sheet["Wires"] = [{"Points": [list(p) for p in run]} for _, run in pieces]

    sheet["NetLabels"] = []
    for label, at in labels:                  # a label stays with its wire, or goes with it
        owner = label.get("OwnerWireIndex")
        if owner is not None:
            place = next(((n, k) for n, (i, run) in enumerate(pieces) if i == owner
                          for k in range(len(run) - 1) if _between(at, run[k], run[k + 1])), None)
            if place is None:
                continue
            a, b = pieces[place[0]][1][place[1]:][:2]
            along = (abs(at[0] - a[0]) + abs(at[1] - a[1])) / (abs(b[0] - a[0]) + abs(b[1] - a[1]))
            label.update(OwnerWireIndex=place[0], SegmentIndex=place[1], AlongT=along)
        sheet["NetLabels"].append(label)
    return {p for e in edges for p in e}


# ── the reference ────────────────────────────────────────────────────────────────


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
