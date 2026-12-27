# Choosing a model

| You want | Mode |
|---|---|
| The closest match to the file, for any passive part | **Universal** |
| Element values you can read, tune and compare | **Structure-specific** |

## Universal

A macromodel of any passive N-port. Raise **Max order** until the model follows the file. More order means a larger cell.

## Structure-specific

A known circuit, with one value per element.

| Structure | Ports | The circuit |
|---|---|---|
| **Inductor** | 2 | Series R and L, with a capacitor and resistor to ground at each port. Read at one frequency |
| **Inductor (wideband)** | 2 | Adds skin effect, the capacitance across the coil and a substrate network. Fitted over the band |
| **Inductor (center tap)** | 3 | Two coupled half coils and the tap. Fitted over the band |
| **MIM capacitor** | 2 | Series C with its own R and L, and a capacitor to ground at each port. Also for finger capacitors |
| **Tline (RLGC)** | 2 | A ladder of R, L, G and C stages |
| **Wilkinson (in-phase)** | 3 | Divider with equal phases, and the isolation resistor if you want it |
| **Wilkinson (quadrature)** | 3 | Divider with its outputs 90° apart |
| **Balun (transformer)** | 4 | Coupled inductors |
| **Branch-line coupler** | 4 | Four arms, with loss if you want it |

The structure must have as many ports as the file.

> [!TIP]
> For a coil, start with **Inductor (wideband)**. The simple **Inductor** is right at **Extract at** and drifts away from it.

## Example: a spiral inductor

A 2.7 nH spiral, simulated from 0.1 to 20 GHz in circuitRF's planar EM solver. It resonates with itself at 12.5 GHz.

| Model | RMS error | Elements |
|---|---|---|
| Inductor, extracted at 3 GHz | 0.046 | 6 |
| Inductor (wideband), 1 segment | 0.025 | 13 |
| Inductor (wideband), automatic segments (it chose 2) | 0.015 | 22 |
| Universal, max order 2 | 0.014 | 36 |
| Universal, max order 4 | 0.0010 | 60 |
| Universal, max order 6 | 0.0007 | 84 |

The one-segment wideband model:

![File and model of the spiral: they agree to about 12 GHz and part above it](img/plot.svg)

Up to 12 GHz the two lines lie on each other. Above that they part: one segment cannot follow a coil past its self-resonance, and the fit stops
at 1.2 times that frequency. Most of the error comes from there: with the fit range ending at 10 GHz, the same model's RMS error is 0.002.

So for a circuit below 10 GHz, the small model with readable values is the better choice. For harmonics at 15 or 20 GHz, use Universal.
