"""snp2le in circuitRF: a Touchstone file as a lumped-element cell.

The panel's controls stand where snp2le's own window has them. Every fit is snp2le's (``snp2le_api``); what is placed is
written by ``cell``; the rest here is the conversation with circuitRF.
"""

from __future__ import annotations

import os

import cell
import snp2le_api
from circuitrf_plugin import HostError, Placed, Plot, Plugin, Reply, Schematic, Smith, Table, error, info, warning
from snp2le_api import Failed, Snp2le, StillFitting, STRUCTURES

UNIVERSAL = "Universal (any N-port)"
STRUCTURE = "Structure-specific"
KEYS = {name: key for key, name, _, _ in STRUCTURES}
NAMES = {key: name for key, name, _, _ in STRUCTURES}
PORTS = {key: ports for key, _, ports, _ in STRUCTURES}
OPTIONS = {key: options for key, _, _, options in STRUCTURES}

#: How long an update waits for a fit. Past it the fit goes on, and the Fit button waits for it with Stop beside it.
UPDATE_SECONDS = 24.0

VIEWS = ("circuit", "values", "smith", *("%s%d" % (row, n) for row in ("magnitude", "phase") for n in (1, 2, 3, 4)))

plugin = Plugin(api_version=3)
snp2le = Snp2le()


class Panel:
    """What one request leaves for the next: the file the band was read from, and whether the instance has been read."""
    file = None
    opened = False


def _instance(ctx) -> dict:
    return (ctx.context or {}).get("instance") or {}


def _reference(ctx) -> bool:
    """Whether the instance has a reference pin, which the cell then has too."""
    i = _instance(ctx)
    return bool((i.get("snp") or {}).get("hasReferencePin")) or str((i.get("parameters") or {}).get("RefNode")).lower() == "true"


def _start(p, ctx) -> dict:
    """The values a panel opens with: the instance's file, and for a converted cell the options it was made with. The last
    ones used were another file's. Headless, what was given stands."""
    if Panel.opened or ctx.headless:
        return {}
    Panel.opened = True
    i = _instance(ctx)
    made = i.get("derivedFrom") or {}
    file = made.get("file") or (i.get("snp") or {}).get("file")
    if not file:
        return {}
    options = {k: v for k, v in (made.get("options") or {}).items() if k in p and k != "file"}
    if options:
        Panel.file = file          # its band is one of the options
    return dict(options, file=file)


def _value(p, name):
    v = p.get(name)
    return v["value"] if isinstance(v, dict) and "value" in v else v


def _file(p, ctx) -> str:
    file = p.get("file") or ((_instance(ctx).get("snp") or {}).get("file") if ctx.headless else None)
    if not file:
        raise Failed("Choose a Touchstone file.")
    return file


def _settle(p, ctx):
    """The file, the parameters in force, and what circuitRF should show for the ones that followed from the file."""
    changed = _start(p, ctx)
    p = dict(p, **changed)
    file = p["file"] = _file(p, ctx)
    about = snp2le.info(file)
    if file != Panel.file and not ctx.headless:      # another file: its own band and a structure of its port count, as snp2le does
        Panel.file = file
        changed.update(f_min=about["start"], f_max=about["stop"])
        if about["structure"] and PORTS[KEYS[p["structure"]]] != about["ports"]:
            changed["structure"] = NAMES[about["structure"]]
        p.update(changed)
    return file, p, about, changed


def _options(p, about) -> dict:
    """The controls as snp2le's options."""
    low, high = _value(p, "f_min") or about["start"], _value(p, "f_max") or about["stop"]
    if low >= high:
        raise Failed("The fit range ends before it starts.")
    end = lambda f, edge: None if abs(f - edge) <= 1e-6 * edge else f       # the file's own edge, however it was shown
    key = KEYS[p["structure"]]
    mode = "structure" if p["mode"] == STRUCTURE else "universal"
    if mode == "structure" and PORTS[key] != about["ports"]:
        raise Failed("%s needs a %d-port file; this one has %d." % (p["structure"], PORTS[key], about["ports"]))
    count = lambda v: 0 if v == "auto" else int(v)
    basic = bool(p["basic"])
    return {"mode": mode, "structure": key, "f_ext": _value(p, "f_ext"), "stages": p["stages"], "isolation": p["isolation"],
            "basic": basic, "segments": 0 if basic else count(p["segments"]), "center_tap": count(p["center_tap"]),
            "peak_q": p["peak_q"], "measured": p["measured"], "max_order": p["max_order"], "passivity": p["passivity"],
            "ceiling": _value(p, "ceiling") if p["passivity"] else 1.0, "thermal_noise": p["thermal_noise"], "dc_pin": p["dc_pin"],
            "f_min": end(low, about["start"]), "f_max": end(high, about["stop"])}


def _name(p, ctx) -> str:
    """The cell's name: the one given, the converted cell's own, else the file's, or the instance's when the file's makes none.
    A name already in the workspace is circuitRF's question: replace, or a new name."""
    if p.get("name"):
        return cell.name_from(p["name"], "model")
    again = ((ctx.context or {}).get("convertAgain") or {}).get("cell")
    if again:
        return cell.name_from(again, "model")
    stem = os.path.splitext(os.path.basename(p.get("file") or ""))[0]
    return cell.name_from(stem, cell.name_from(_instance(ctx).get("name") or "", "model"))


def _enabled(p) -> dict:
    universal = p["mode"] != STRUCTURE
    has = () if universal else OPTIONS[KEYS[p["structure"]]]
    on = {"structure": not universal, "max_order": universal, "passivity": universal, "thermal_noise": universal,
          "dc_pin": universal, "ceiling": universal and p["passivity"]}
    on.update({name: name in has for name in ("f_ext", "stages", "isolation", "basic", "segments", "center_tap", "peak_q", "measured")})
    if p["basic"]:
        on["segments"] = False
    return {name: False for name, yes in on.items() if not yes}


def _fit(p, ctx, seconds):
    file, p, about, changed = _settle(p, ctx)
    fit = snp2le.fit(file, _options(p, about), seconds, ctx.progress, ctx.check)
    return file, p, about, changed, fit


# ── what the panel shows ─────────────────────────────────────────────────────────


def _g(v, digits=3) -> str:
    return "-" if v is None else "%.*g" % (digits, v)


def _readouts(file, about, fit) -> dict:
    band = "%s to %s GHz" % (_g(fit["band"][0] / 1e9, 4), _g(fit["band"][1] / 1e9, 4))
    if fit["physical"]:
        order = "extracted at %s GHz" % _g(fit["fExt"] / 1e9, 4) if fit["fExt"] else "fitted over the band"
    else:
        order = "%d (%d poles)" % (fit["order"], fit["poles"])
    return {
        "r_file": "%s, %d ports, %d points" % (os.path.basename(file), about["ports"], about["points"]),
        "r_model": NAMES[fit["structure"]] if fit["structure"] else "Universal",
        "r_band": band, "r_rms": _g(fit["rms"]), "r_order": order,
        "r_passive": "passive" if fit["physical"] else "%s, σmax %s" % ("passive" if fit["passive"] else "not passive", _g(fit["sigmaMax"], 4)),
        "r_noise": "thermal, from its resistors" if fit["physical"] else fit["noise"], "r_version": "snp2le %s" % fit["version"],
    }


def _shown(ports: int) -> list:
    """The four S-parameters plotted, as (i, j) from 0: what snp2le opens on."""
    return [(0, 0), (1, 0), (0, 1), (1, 1)] if ports == 2 else [(0, 0)] if ports == 1 else \
        [(0, 0), (1, 0), (2, 0), (1, 1)] if ports == 3 else [(0, 0), (1, 0), (2, 0), (3, 0)]


def _views(ctx, fit, sheet) -> dict:
    ports = len(fit["ports"])
    shown, matched = _shown(ports), [(i, i) for i in range(min(ports, 4))]
    data = Plot()
    data.axis("freq", "Hz", fit["freq"])
    for i, j in dict.fromkeys(shown + matched):
        for source in ("file", "model"):
            data.cube("S%d%d_%s" % (i + 1, j + 1, source), ["freq"], [complex(*at[i][j]) for at in fit[source]])

    def draw(view, which, y, colours=("blue",)):
        view.share_data(data)
        for i, j in which:
            view.trace("S%d%d_file" % (i + 1, j + 1), y=y, label="file" if len(which) == 1 else "S%d%d file" % (i + 1, j + 1), color="gray", width=2)
        for n, (i, j) in enumerate(which):
            view.trace("S%d%d_model" % (i + 1, j + 1), y=y, label="model" if len(which) == 1 else "S%d%d model" % (i + 1, j + 1), color=colours[n % len(colours)], line="dashed")
        return view

    plots = {}
    for n in range(4):
        for row, y, unit in (("magnitude", "db20", "dB"), ("phase", "phase", "degrees")):
            plots["%s%d" % (row, n + 1)] = None if n >= len(shown) else \
                draw(Plot(title="S%d%d" % (shown[n][0] + 1, shown[n][1] + 1), y={"label": unit}, legend="inside"), [shown[n]], y)

    values = Table(["Element", "Value", "", "Tolerance %"])
    for label, value, unit, drift in fit["values"]:
        values.row(label, *cell.engineering(value, unit, 4), "" if drift is None else "%.1f" % drift)
    return {
        **plots,
        "smith": draw(Smith(legend="inside"), matched, "none", ("blue", "red", "green", "orange")),
        "values": values,
        "circuit": Schematic(csch=ctx.stage("cell.csch", sheet)) if sheet
        else Schematic(cnl=ctx.stage("circuit.cnl", cell.netlist(fit, "model", _reference(ctx))), note=None if fit["physical"] else cell.NOTE),
    }


def _messages(p, about, fit, sheet) -> list:
    out = [info(text) for text in fit["messages"]]
    if about["notThermal"]:
        out.insert(0, warning("This file's noise is not thermal, and the model does not carry it."))
    if fit["physical"] and not sheet:
        out.append(info("No drawing fits this model, so its netlist is drawn."))
    if not fit["physical"] and fit["noise"] == "not added":
        out.insert(0, warning("Thermal noise was not added."))
    return out


def _reply(p, ctx, seconds) -> Reply:
    base = dict(p)
    changed = {}
    try:
        file, base, about, changed, fit = _fit(p, ctx, seconds)
        sheet = cell.schematic(fit, _reference(ctx))
    except StillFitting:
        return Reply(messages=[warning("Still fitting. Press Fit to wait for it.")], enabled=_enabled(base))
    except Failed as e:
        views = {name: None for name in VIEWS}
        return Reply(messages=[error(str(e))], views=views, enabled=dict(_enabled(base), commit=False), set=changed)
    return Reply(readouts=_readouts(file, about, fit), views=_views(ctx, fit, sheet),
                 messages=_messages(base, about, fit, sheet), enabled=_enabled(base), set=changed)


# ── the requests ─────────────────────────────────────────────────────────────────


@plugin.update
def update(p, ctx):
    return _reply(p, ctx, UPDATE_SECONDS)


@plugin.action("fit")
def fit_now(p, ctx):
    return _reply(p, ctx, None)


@plugin.action("window")
def open_window(p, ctx):
    try:
        snp2le.open_window(_file(p, ctx))
        return Reply(messages=[info("Opened in snp2le.")], enabled=_enabled(p))
    except Failed as e:
        return Reply(messages=[error(str(e))], enabled=_enabled(p))


@plugin.action("updates")
def check_for_updates(p, ctx):
    said = _updates(ctx)
    return Reply(messages=[said], enabled=_enabled(p))


def _updates(ctx) -> dict:
    ask = lambda action: ctx.host("requirements", action=action, package=snp2le_api.PACKAGE)
    try:
        found = ask("check")
        if found.get("declined"):
            return info("Not checked.")
        if not found["newer"]:
            return info("snp2le %s is the newest." % found["installed"])
        done = ask("upgrade")
        if done.get("declined"):
            return info("snp2le %s kept; %s is out." % (found["installed"], found["newest"]))
        snp2le.restart()
        return info("snp2le %s installed. Press Fit to use it." % done["installed"])
    except HostError as e:
        return error(str(e))


@plugin.commit
def place(p, ctx):
    export = p["format"] if ctx.headless else "cell"
    try:
        file, p, about, _, fit = _fit(p, ctx, None)
        name, reference = _name(p, ctx), _reference(ctx)
        sheet = cell.schematic(fit, reference) if export == "cell" else None
    except Failed as e:
        return Placed([], [error(str(e))])
    figures = {"order": fit["order"], "rms": fit["rms"], "sigmaMax": fit["sigmaMax"], "noise": fit["noise"]}
    messages = [m for m in _messages(p, about, fit, True) if m["severity"] == "warning"]
    text = cell.netlist(fit, name, reference)

    if export != "cell":
        text = text if export == "cnl" else fit["netlists"][export].replace(snp2le_api.MODEL_NAME, name)
        report = dict(figures, toolVersion="snp2le %s" % fit["version"], name=name, ports=len(fit["ports"]),
                      structure=fit["structure"], messages=fit["messages"], fileNoiseNotThermal=about["notThermal"])
        return Placed([], messages, exports=[ctx.stage(name + {"cnl": ".cnl", "vacask": ".inc", "ngspice": ".lib"}[export], text)], report=report)

    if sheet:
        made = {"name": name, "files": [ctx.stage(name + ".csch", sheet)]}
    else:
        made = {"name": name, "files": [ctx.stage(name + ".cnl", text)]}
        if not fit["physical"]:
            made["note"] = cell.NOTE
        else:
            messages.append(info("No drawing fits this model, so its netlist was drawn."))
    options = {k: _value(p, k) for k in p if k not in ("file", "format", "name")}
    made["derivedFrom"] = {"file": file, "toolVersion": "snp2le %s" % fit["version"], "options": options, "fit": figures}
    i = _instance(ctx)
    if i.get("type") and i["type"] != "cell":
        made["replaces"] = {"schematic": i["schematic"], "instance": i["name"]}
    return Placed([made], messages)


if __name__ == "__main__":
    try:
        plugin.run()
    finally:
        snp2le.stop()
