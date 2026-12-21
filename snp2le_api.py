"""Everything this plugin asks of snp2le, and the only file in it that does (brief S2L-4 R-s2l4-2).

Imported, it is :class:`Snp2le`: start a fit, watch it, stop it. Run as a program, it is the worker that class starts,
which is where snp2le is imported. The two are separate processes so that a fit can be stopped at once, whatever it is
computing, and so that a new snp2le is used as soon as it is installed.

They speak one JSON object per line. When snp2le writes its own result as JSON, only the worker changes.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time

PACKAGE = "snp2le"
#: What a netlist calls the model until it is written under a name of its own.
MODEL_NAME = "snp2le_model_name"

#: snp2le's structures, in its own order: key, name, ports, and what it can be told (its window's own controls).
STRUCTURES = (
    ("inductor-pi", "Inductor", 2, ("f_ext",)),
    ("inductor-wideband", "Inductor (wideband)", 2, ("basic", "segments", "peak_q", "measured")),
    ("inductor-ct", "Inductor (center tap)", 3, ("basic", "center_tap", "peak_q", "measured")),
    ("mim-cap", "MIM capacitor", 2, ("f_ext",)),
    ("tline-rlgc", "Tline (RLGC)", 2, ("f_ext", "stages")),
    ("wilkinson-inphase", "Wilkinson (in-phase)", 3, ("f_ext", "isolation")),
    ("wilkinson", "Wilkinson (quadrature)", 3, ("f_ext",)),
    ("balun", "Balun (transformer)", 4, ("f_ext",)),
    ("branchline", "Branch-line coupler", 4, ("f_ext", "isolation")),
)


class Failed(Exception):
    """snp2le could not do what was asked. The message is for the panel."""


class StillFitting(Exception):
    """The fit was not done in the time given. It goes on, and asking for the same one again waits for it."""


class Snp2le:
    """The worker process and the last fit it did."""

    def __init__(self):
        self._process = self._reader = None
        self._lines: "queue.Queue" = queue.Queue()
        self._running = None        # the key of the fit the worker is computing
        self._progress = (None, "")
        self._done: dict = {}       # the last few answers, by key

    # asking

    def info(self, file: str) -> dict:
        """The file's ports, band and reference, the state of its noise rows, and the installed snp2le's version."""
        return self._ask({"op": "info", "file": file, "stamp": _stamp(file)}, None, lambda *_: None, lambda: None)

    def fit(self, file: str, options: dict, seconds, progress, check) -> dict:
        """The fit of ``file`` with ``options``. ``progress(fraction, text)`` and ``check()`` are called while it runs;
        ``check`` raises to stop it. After ``seconds`` (None waits as long as it takes) it raises :class:`StillFitting`."""
        return self._ask({"op": "fit", "file": file, "stamp": _stamp(file), "options": options}, seconds, progress, check)

    def _ask(self, request: dict, seconds, progress, check) -> dict:
        key = json.dumps(request, sort_keys=True)
        if key not in self._done:
            if self._running not in (None, key):
                self.stop()
            if self._running is None:
                self._send(request, key)
            try:
                answer = self._wait(seconds, progress, check)
            except StillFitting:
                raise
            except BaseException:
                self.stop()
                raise
            if "error" in answer:
                raise Failed(answer["error"])
            while len(self._done) >= 8:
                self._done.pop(next(iter(self._done)))
            self._done[key] = answer
        return self._done[key]

    def _wait(self, seconds, progress, check) -> dict:
        end = None if seconds is None else time.monotonic() + seconds
        progress(*self._progress)
        while True:
            check()
            try:
                line = self._lines.get(timeout=0.1)
            except queue.Empty:
                if end is not None and time.monotonic() > end:
                    raise StillFitting()
                continue
            if line is None:
                self.stop()
                raise Failed("snp2le stopped unexpectedly. The plugin's log says why.")
            if "progress" in line:
                self._progress = (line["progress"], line["text"])
                progress(*self._progress)
                continue
            self._running, self._progress = None, (None, "")
            return line

    # the process

    def _send(self, request: dict, key: str) -> None:
        if self._process is None or self._process.poll() is not None:
            self._lines = queue.Queue()
            self._process = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__)], stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, encoding="utf-8")
            self._reader = threading.Thread(target=_read, args=(self._process.stdout, self._lines), daemon=True)
            self._reader.start()
        self._running, self._progress = key, (None, "Starting snp2le")
        try:
            self._process.stdin.write(json.dumps(request) + "\n")
            self._process.stdin.flush()
        except OSError:
            self.stop()
            raise Failed("snp2le did not start. The plugin's log says why.")

    def stop(self) -> None:
        """End the fit in progress, and the worker with it."""
        self._running, self._progress = None, (None, "")
        process, self._process = self._process, None
        if process is not None:
            process.kill()
            process.wait()
            self._reader.join(5)         # it ends with the worker's output; left reading, it would abort this process at exit

    def restart(self) -> None:
        """Forget every answer: another snp2le is installed."""
        self.stop()
        self._done.clear()

    @staticmethod
    def open_window(file: str) -> None:
        """snp2le's own window on ``file``, a program of its own that outlives this one."""
        apart = {"creationflags": 0x00000208} if os.name == "nt" else {"start_new_session": True}   # detached, own group
        window = subprocess.Popen([sys.executable, "-m", PACKAGE, file], cwd=os.path.dirname(os.path.abspath(file)),
                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **apart)
        try:
            if window.wait(1.5) != 0:
                raise Failed("snp2le's window did not open.")
        except subprocess.TimeoutExpired:
            pass


def _stamp(file: str) -> list:
    """What changes when the file does, so an edited file is fitted again."""
    try:
        s = os.stat(file)
    except OSError as e:
        raise Failed("%s cannot be read: %s." % (os.path.basename(file), e.strerror))
    return [s.st_mtime_ns, s.st_size]


def _read(stdout, lines) -> None:
    for line in stdout:
        lines.put(json.loads(line))
    lines.put(None)


# ── the worker: from here on, snp2le ─────────────────────────────────────────────


def _worker() -> None:
    wire = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)                    # anything printed goes to the log, never between two lines
    sys.stdout = sys.stderr

    def say(message: dict) -> None:
        wire.write(json.dumps(message) + "\n")

    for line in sys.stdin:
        request = json.loads(line)
        try:
            say(_info(request["file"]) if request["op"] == "info" else _fit(request["file"], request["options"], say))
        except Exception as e:       # a file it cannot read, a release it does not know: said, and the worker goes on
            import traceback
            traceback.print_exc()
            say({"error": "snp2le: %s" % (str(e) or type(e).__name__)})


def _info(file: str) -> dict:
    import snp2le
    from snp2le.core import io, structures
    net = io.load_touchstone(file)
    info = io.info_for(net)
    above = [float(f) for f in net.f if f > 0]
    return {"version": snp2le.__version__, "ports": int(info.n_ports), "points": int(info.n_points),
            "start": above[0] if above else 0.0, "stop": above[-1] if above else 0.0, "z0": float(info.z0),
            "structure": structures.default_structure(info.n_ports), "notThermal": _not_thermal(net)}


def _not_thermal(net) -> bool:
    """Whether the file's noise rows are not those of a passive part at 290 K, whose noise its S-parameters give: at a
    source reflection G its noise factor is one over its available gain."""
    import numpy as np
    if net.nports != 2 or not net.noisy or len(net.f) < 2:
        return False
    inside = (net.f >= net.noise_freq.f[0]) & (net.f <= net.noise_freq.f[-1])     # skrf gives the rows at the file's points
    if not inside.any():
        return False
    s = net.s[inside]
    fmin, opt = 10 ** (np.asarray(net.nfmin_db)[inside] / 10), np.asarray(net.g_opt)[inside]
    rn = np.asarray(net.rn)[inside] / np.real(net.z0[0, 0])
    for g in (0.0, 0.5, 0.5j):
        f = fmin + 4 * rn * abs(g - opt) ** 2 / ((1 - abs(g) ** 2) * abs(1 + opt) ** 2)
        out = s[:, 1, 1] + s[:, 0, 1] * s[:, 1, 0] * g / (1 - s[:, 0, 0] * g)
        gain = (1 - abs(g) ** 2) * abs(s[:, 1, 0]) ** 2 / (abs(1 - s[:, 0, 0] * g) ** 2 * (1 - abs(out) ** 2))
        if np.any(abs(10 * np.log10(np.maximum(f * gain, 1e-30))) > 0.2):
            return True
    return False


def _fit(file: str, o: dict, say) -> dict:
    import numpy as np
    import snp2le
    from snp2le.core import engine, io, netlist
    from snp2le.core.state import ConverterState
    from snp2le.core.structures import inductor_fit

    net = io.load_touchstone(file)
    state = ConverterState(
        mode=o["mode"], structure_key=o["structure"], f_extract=o["f_ext"], n_segments=o["stages"],
        iso_resistor=o["isolation"], basic_model=o["basic"], coil_segments=o["segments"], center_tap=o["center_tap"],
        peak_q_weight=inductor_fit.DEFAULT_PEAK_Q_WEIGHT if o["peak_q"] else 0.0,
        shunt_accuracy=inductor_fit.DEFAULT_SHUNT_ACCURACY if o["measured"] else 0.0,
        max_order=o["max_order"], enforce_passivity=o["passivity"], passivity_ceiling=o["ceiling"],
        thermal_noise=o["thermal_noise"], dc_pin=o["dc_pin"], f_min=o["f_min"], f_max=o["f_max"], source_path=file)
    r = engine.convert(state, net, progress=lambda f, text: say({"progress": f, "text": text}))
    if not r.ok:
        return {"error": "snp2le: %s" % r.error}

    ir = r.ir
    ir.name = MODEL_NAME
    waves = lambda s: None if s is None else [[[[float(v.real), float(v.imag)] for v in row] for row in at] for at in np.asarray(s)]
    number = lambda v: None if v is None or not np.isfinite(v) else float(v)
    noise = getattr(r, "noise", None)
    return {
        "version": snp2le.__version__, "mode": o["mode"], "structure": o["structure"] if o["mode"] == "structure" else None,
        "order": int(r.model_order), "poles": int(r.n_poles), "rms": number(r.rms_error), "sigmaMax": number(r.sigma_max),
        "passive": bool(r.passive), "fExt": number((r.metrics or {}).get("f_extract")),
        "noise": "thermal" if r.physical or (noise is not None and noise.ok) else "noiseless" if noise is None else "not added",
        "band": [float(r.freq[0]), float(r.freq[-1])], "messages": [str(m) for m in r.messages],
        "values": [[str(label), float(value), str(unit), number(r.value_drift.get(label))] for label, value, unit in r.value_rows],
        **_circuit(ir),
        "netlists": {"vacask": netlist.render_vacask(ir), "ngspice": netlist.render_ngspice(ir)},
        "freq": [float(f) for f in r.freq], "file": waves(r.data_s), "model": waves(r.model_s),
    }


def _circuit(ir) -> dict:
    """snp2le's circuit: its ports, elements and couplings."""
    return {
        "ports": [str(p) for p in ir.ports], "physical": bool(ir.physical),
        "elements": [{"kind": e.kind, "name": e.name, "nodes": list(e.nodes), "value": float(e.value), "ctrl": list(e.ctrl),
                      "silent": e.kind == "R" and (e.noisy is False or (e.noisy is None and not ir.physical))} for e in ir.elements],
        "couplings": [[a, b, float(k)] for a, b, k in ir.couplings],
    }


if __name__ == "__main__":
    _worker()
