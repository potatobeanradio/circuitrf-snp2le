# snp2le for circuitRF

This is the [circuitRF](https://github.com/potatobeanradio/circuitRF) plugin. The program that does the fitting is
[snp2le](https://github.com/iic-jku/snp2le), a separate project.

It turns the Touchstone file on an SnP block into a cell of lumped elements. The cell simulates in every analysis, with noise, and goes into every
netlist circuitRF writes.

- **Universal**: a passive rational macromodel of any N-port.
- **Structure-specific**: an inductor, capacitor, line, Wilkinson divider, balun or coupler, with real element values
  as the cell's variables.

## Install

In circuitRF, open Settings ▸ Plugins and pick snp2le from the list, or paste this repository's address. It needs a
circuitRF newer than 1.11.1 and Python 3.10 or later; circuitRF installs snp2le itself for it.

## Use

Right-click an SnP block and choose **Convert to Lumped Element…**, set the options, and press **Place Result as Cell**.

From the command line, for another simulator:

```
circuitRF plugin run circuitrf.snp2le --set file=filter.s2p --set format=vacask --export filter.inc
```

`format` is `cnl`, `vacask` or `ngspice`.

## Files

| File | What it is |
|---|---|
| `main.py` | the panel and its requests |
| `snp2le_api.py` | everything asked of snp2le, in a process of its own |
| `cell.py` | the result as a cell: its name, its values and its netlist |
| `template.py` | a structure's drawing: choosing it, taking out what the fit lacks, setting its values |
| `templates/` | one drawn schematic per structure |
| `docs/` | the Help pages, opened by the panel's Help button. Pictures are SVG, with a `-dark` twin for the dark theme |
| `requirements.txt` | the snp2le release it was tested with |
| `tools/` | makes the templates' netlists, the fits the template tests compare, and the release zip |
| `circuitrf_plugin/` | circuitRF's Python helper, a copy of its `tools/plugin-python/circuitrf_plugin` |

## Develop

In circuitRF, Settings ▸ Plugins ▸ **Link Folder…** and choose this folder: the plugin runs from here, and an edit takes
effect the next time its window opens.

## Test

The tests are circuitRF's, because they place and simulate the result there. Clone both repositories side by side (or
set `CRF_SNP2LE_PLUGIN` to this folder), have snp2le installed in the Python that `CRF_SNP2LE_PYTHON` names, and in
circuitRF run:

```
dotnet test tests/Ui.Tests --filter "FullyQualifiedName~Snp2le"
dotnet test tests/Ui.Tests --filter "FullyQualifiedName~Snp2le" --settings circuitrf.benchmark.runsettings
```

## Release

With circuitRF cloned beside this repository, set `version` in `plugin.json`, commit, and run:

```
tools/release.sh
```

It tests the plugin, builds the zip, publishes the GitHub release, and commits circuitRF's signed plugin list. `--check` stops before anything is
published; `--help` says the rest.

## License

snp2le is installed from the package index under the Apache License 2.0: `LICENSE`, its text, is what you accept when
you allow the plugin. The files here are MIT: `LICENSE-plugin.txt`.
