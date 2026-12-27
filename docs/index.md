# snp2le

Turns the Touchstone file on an SnP block into a cell of resistors, inductors, capacitors and controlled sources. The cell works at DC, in a
transient and in harmonic balance, and goes into every netlist circuitRF writes.

The fitting is done by [snp2le](https://github.com/iic-jku/snp2le), an open-source program by Simon Dorrer at Johannes Kepler University Linz.
circuitRF installs it with this plugin.

- [Choosing a model](models.md): macromodel or equivalent circuit, and which structure.
- [Options and results](options.md): every control, every number, and what the messages mean.

## Convert a block

1. Save the schematic.
2. Right-click the SnP block. **Convert to Lumped Element…** is at the bottom of its menu.

   ![The SnP block's right-click menu, with Convert to Lumped Element at the bottom](img/menu.svg)

3. Choose the **Mode**. Structure-specific also needs a **Structure**. The fit runs again at each change.

   ![The snp2le panel with a spiral inductor fitted](img/panel.svg)

4. Open **Plot** and compare the model (dashed) with the file (grey). [Is the fit good enough?](options.md#is-the-fit-good-enough) says what to look for.
5. Press **Place Result as Cell** and name the cell.

The cell takes the block's place, with the same pins and wires.

You can also open the plugin from **Tools ▸ Plugins** and choose a file. The cell is then added to the workspace, and you place it yourself.

## What you get

An ordinary cell. Open it, tune it, use it in other schematics. An equivalent circuit is drawn with its values in one VAR block:

![The placed cell of an inductor, its values listed under the circuit](img/cell.svg)

> [!NOTE]
> A macromodel's elements only reproduce the S-parameters at the ports. They are not parts of the device, so do not tune them one by one.

## Convert again, or go back

Right-click the converted cell:

- **Convert Again** opens this panel with the same file and options, and places over the same cell.
- **Revert to S-Parameters** puts the SnP block back. The cell stays in the workspace.

Both need the schematic saved. If the file changes later, `circuitRF check` on the workspace says that the cell is out of date.

## What cannot be converted

- **An active file**, such as a transistor or an amplifier. The model is passive, so it cannot have gain.
- **A de-embedding block**, which has no network of its own.

## From a terminal

Allow the plugin once in circuitRF first. Then, for a netlist file:

```
circuitRF plugin run circuitrf.snp2le --set file=filter.s2p --set format=vacask --export filter.inc
```

`format` is `cnl` (circuitRF), `vacask` or `ngspice`. Any option can be set the same way, by the name in the last column of
[Options and results](options.md#options).
