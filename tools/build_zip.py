#!/usr/bin/env python3
"""Zips this plugin for a release: the asset circuitRF's ``plugins/index.json`` names, and its SHA-256.

    python3 tools/build_zip.py [-o folder]

The same files give the same bytes, whoever builds them, so the SHA-256 in the index can be checked against the tree.
"""

import argparse
import hashlib
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
#: What a person's computer has no use for: this folder, and what running the plugin leaves behind.
SKIP = {"tools", "__pycache__"}


def files():
    for folder, inner, names in os.walk(ROOT):
        inner[:] = sorted(d for d in inner if d not in SKIP and not d.startswith("."))
        for name in sorted(names):
            if not name.startswith(".") and not name.endswith((".pyc", ".zip", ".cnl")) and name != "requirements.upgraded.txt":
                yield os.path.join(folder, name)


def main():
    with open(os.path.join(ROOT, "plugin.json"), encoding="utf-8") as f:
        version = json.load(f)["version"]
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-o", "--out", default=".")
    out = ap.parse_args().out
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "circuitrf-snp2le-%s.zip" % version)
    with zipfile.ZipFile(path, "w") as z:
        for file in files():
            with open(file, "rb") as f:
                data = f.read().replace(b"\r\n", b"\n")       # a Windows checkout's line ends are not the file's
            entry = zipfile.ZipInfo(os.path.relpath(file, ROOT).replace(os.sep, "/"), (2026, 1, 1, 0, 0, 0))
            entry.external_attr, entry.create_system = 0o644 << 16, 3
            z.writestr(entry, data)                           # stored: compressors differ between Python builds
    with open(path, "rb") as f:
        print(hashlib.sha256(f.read()).hexdigest(), path)


if __name__ == "__main__":
    main()
