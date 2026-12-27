# Options and results

Options that do not apply to the chosen mode or structure are greyed.

## Options

For both modes:

| Option | What it does | Name |
|---|---|---|
| **Touchstone file** | The file to convert | `file` |
| **Mode**, **Structure** | See [Choosing a model](models.md) | `mode`, `structure` |
| **Fit from**, **to** | The band to fit. Starts as the whole file. A band that covers only what you need gives a closer fit | `f_min`, `f_max` |

Universal:

| Option | What it does | Name |
|---|---|---|
| **Max order** | The most the model may grow to. Higher follows the file more closely, in a larger cell | `max_order` |
| **Enforce passivity** | Keeps the model from producing energy. Leave it on, above all for a transient | `passivity` |
| **Passivity ceiling** | 1.0 is strictly passive. A little more, such as 1.02, trades that for a closer fit | `ceiling` |
| **Thermal noise** | Adds the noise of the file's loss. Without it the cell is noiseless. Needs **Enforce passivity** and a ceiling of 1.0 | `thermal_noise` |
| **DC pin** | If the file has a point at 0 Hz, makes the model's DC resistance the file's. Otherwise it does nothing | `dc_pin` |

Structure-specific:

| Option | For | What it does | Name |
|---|---|---|---|
| **Extract at** | All but the wideband and center-tap inductors | The frequency the values are read at. Use your operating frequency | `f_ext` |
| **Stages** | Tline | Sections in the ladder. A longer line needs more | `stages` |
| **Isolation R / loss** | Wilkinson (in-phase), branch-line | Includes the isolation resistor, or the arms' loss | `isolation` |
| **Basic model** | Wideband and center tap | The same small circuit for every coil: one segment, one skin section. For comparing coils | `basic` |
| **Segments** | Wideband | Splits a coil used near or above its self-resonance into 2 or 3 sections. **auto** picks the fewest that fit well | `segments` |
| **Center tap** | Center tap | The tap's port. **auto** finds it from the data | `center_tap` |
| **Peak-Q weight** | Wideband and center tap | Fits L and Q more closely around the peak Q, such as for an oscillator's tank | `peak_q` |
| **Measured data** | Wideband and center tap | Keeps low-frequency measurement noise from spoiling the substrate values. Not needed for EM data | `measured` |

## Is the fit good enough?

1. **On Plot, look at the band you will use.** The dashed line should lie on the grey one. A gap outside your band does not matter.
2. **Read RMS error**: how far the model's S-parameters are from the file's, on average, over the fit range. 0 is exact. 0.01 is close for a circuit
   with real element values.
3. **Read Passivity.** A σmax of 1 or less is passive.
4. **Read the messages.** They name the values that the data does not decide.

If it is not good enough:

- narrow **Fit from** and **to** to the band you need;
- Universal: raise **Max order**;
- a coil: use **Inductor (wideband)**, with **Segments** on **auto**;
- a line: raise **Stages**;
- otherwise use **Universal**.

## Results

| Row | Meaning |
|---|---|
| **Fit range** | The band asked for. A coil may be fitted over less; the messages say so |
| **RMS error** | The average distance from the file |
| **Passivity** | Universal: judged against **Passivity ceiling**, with the largest gain, σmax, beside it. Above a ceiling of 1.0, go by σmax |
| **Order** | Universal: the order the fit used, which can be below **Max order**. Structure: how the values were found |
| **Noise** | Whether the cell makes thermal noise. A structure's resistors always do |

**Tolerance %** in the table of values is how far the file's own value at **Extract at** is from the model's. It is large when one value stands for
two unequal sides. Blank means there is none for that structure.

## Messages

| Message | What to do |
|---|---|
| *Still fitting. Press Fit to wait for it.* | A large file takes a while. Press **Fit**; **Stop** beside it ends the fit |
| *… needs a 3-port file; this one has 2.* | Choose a structure with the file's number of ports |
| *The fit range ends before it starts.* | **Fit from** is above **to** |
| *data above … not fitted (beyond 1.2 x SRF)* | Normal for a coil. Use **Universal** if you need those frequencies |
| *… not determined by the data* | Those values can change a lot without changing the fit. Do not read meaning into them. **Basic model** has fewer |
| *passivity enforced* | Normal. The RMS error shown includes it |
| *Thermal noise was not added.* | The model is not strictly passive. Tick **Enforce passivity**, set the ceiling to 1.0, or try another **Max order** |
| *This file's noise is not thermal, and the model does not carry it.* | The file has noise data of its own. Keep the SnP block for a noise analysis |
| *No drawing fits this model, so its netlist is drawn.* | A coil of more than one segment, or a line of more than two stages. The cell is correct, only less tidy |

## The toolbar

| Button | What it does |
|---|---|
| **Fit** | Runs the fit, and waits as long as it takes |
| **Place Result as Cell** | Makes the cell |
| **Open in snp2le** | Opens the file in snp2le's own window, which has more plots |
| **Check for Updates** | Looks for a newer snp2le, and asks before installing it |
