# Reports

The [experiment-report tool](../tools/report/README.md) turns a completed run
into a report for scientists: one self-contained `report.html` that opens from
a download, and a `report.pdf`. The tool is generic: a versioned **report
profile** says which outputs to show, so other experiments reuse the same tool.

```mermaid
flowchart LR
  R[Run outputs] --> A[analyse<br/>facts.json, values.md, charts]
  P[Report profile<br/>report.yaml] --> A
  A --> F[Agent or skill writes findings<br/>with placeholders]
  F --> B[build<br/>report.html, report.pdf]
  A --> B
```

| Part | Owns | Never contains |
| --- | --- | --- |
| Tool (engine) | Readers, metrics, charts, checksum checks, HTML and PDF rendering | Anything specific to one experiment |
| Report profile | Which files, charts, tables and metrics to show; the limits text; references | Code |
| Agent or skill | Choosing the run and profile; writing the findings | Numbers, or a profile of its own |

## What a report contains

1. **Summary**: run outcome (`verified`, `incomplete`, `failed` or
   `unverified`), checksums, software version, and any problems found while
   reading the run.
2. **Findings**, written by the agent, with every number filled in from the
   computed values.
3. **Results**: one chart and metrics table per series in the profile.
4. **Simulation stages** (GROMACS): parameters as processed by grompp,
   minimization result, energy terms across stages, preprocessing notes.
5. **Integrity and provenance**, **Limits**, **References** and **About this
   report** (engine version, profile checksum).

![Findings and the backbone RMSD chart in the PDF report of the full 100 ps lysozyme run](screenshots/report-findings.png)

## Render a report in Discovery Studio

After a run completes, in the same conversation with the researcher agent:

1. Attach the `lysozyme-report-v1` storage asset (the report profile).
2. Ask:

   > Render a report of this run with the attached report profile.

3. Confirm the analysis job. The agent shows the run outcome, the problems and
   the values it can use.
4. Confirm the build job. The agent verifies `report-SHA256SUMS` and shares
   `report.pdf` and `report.html`.

Each step is a short job on the simulation node pool. A report of a failed or
incomplete run still renders, and says so in its summary.

## Render a report from the Discovery app

The [render-experiment-report skill](../skills/render-experiment-report/SKILL.md)
drives the same tool from GitHub Copilot in the Discovery app, either through
the agent or by submitting the tool directly, and can render local run outputs
offline with Podman.

## Findings and placeholders

`analyse` writes `values.md`, the list of values findings may use, for example:

| Placeholder | Value | Meaning |
| --- | --- | --- |
| `[[ rmsd.final ]]` | 0.0541 nm | Final value of RMSD |
| `[[ energy.md.temperature.mean ]]` | 299 K | Mean of Temperature during md |
| `[[ stages.em.steps ]]` | 388 | Minimization steps of stage em |

Findings are Markdown. The build replaces each placeholder with its value and
unit, and **rejects** findings that contain:

- a decimal number or a quantity with a unit that isn't a placeholder (years,
  counts and DOIs are fine);
- raw HTML, images, code blocks, Quarto shortcodes or `{=format}` blocks;
- links other than `https://` and `#anchors`, or lines of dashes.

Refer to charts and tables as `@fig-ID` and `@tbl-ID`, for example
`@fig-rmsd` or `@tbl-stages`.

## Write a report profile

A profile is a YAML file validated against the
[profile schema](../tools/report/experiment_report/profiles/profile.schema.json).
Version it next to the experiment, like the
[lysozyme profile](../experiments/lysozyme-water/report/v1/report.yaml), and
upload it as its own storage asset, so a report change doesn't need a new
protocol version.

| Field | Purpose |
| --- | --- |
| `schemaVersion`, `experiment`, `title` | Required identity; `description` is optional |
| `extends` | A built-in base profile, such as `gromacs-md` |
| `run.status` | File and expected value, for example `run-status.txt` = `completed` |
| `run.checksums` | `sha256sum`-format files to verify |
| `run.provenance` | `key=value` files to show |
| `run.required` | Files whose absence makes the run `incomplete` |
| `series` | Data series (XVG, CSV or TSV) with optional `columns`, `metrics`, `title`, `caption` and `chart` |
| `tables` | CSV or TSV files shown as tables |
| `gromacs` | Stages (`auto` or a list), file name patterns and energy terms |
| `limits` | Required text shown in every report |
| `references`, `knowledgeBase` | Sources the findings may cite |

Metrics: `initial`, `final`, `mean`, `std`, `min`, `max`, `drift` (linear
slope, in y units per x unit) and `mean_last_Npct`. Units come from file
headers, such as `RMSD (nm)` in XVG files or `time (s)` in CSV headers.

A minimal profile for an experiment that isn't a simulation:

```yaml
schemaVersion: 1
experiment: bench-signal
title: Bench signal
run:
  status: {file: status.txt, expect: done}
  checksums: [SHA256SUMS]
series:
  - id: signal
    file: signal.csv          # header: time (s),signal (mV)
    metrics: [final, mean, drift]
limits: |
  What these results do and do not support.
```

Check a profile with `experiment-report validate --profile report.yaml`.

### GROMACS support

`extends: gromacs-md` adds, for every stage found:

| Read from | Shown |
| --- | --- |
| `{stage}-effective.mdp` (or `{stage}.mdp`) | Integrator, time step, steps, duration, reference temperature and pressure, couplings, position restraints |
| `{stage}.log` | GROMACS version, start and completion, performance in ns/day, minimization convergence |
| `{stage}.edr` | Energy terms with units (potential, temperature, pressure, density by default), read with [pyedr](https://github.com/MDAnalysis/panedr) |
| `{stage}-preprocess.log` | grompp notes, warnings and errors |

`stages: auto` finds every mdrun log and orders stages by start time. Runners
that name files differently override the patterns under `gromacs.files`.
Trajectory analyses such as RMSD stay in the simulation tool; the report reads
their outputs and doesn't recompute them.

![Energy terms of the full lysozyme run read from the EDR files, across the NVT, NPT and production stages](screenshots/report-energy.png)

## Data checks

The engine reports problems instead of hiding them. For example, `gmx gyrate`
writes times with three decimals, so with `-tu ns` the frames of a 2 ps run
share three time values. The report flags the series and doesn't compute a
drift from it. The runner now writes RMSD and radius of gyration in ps, so new
runs avoid this; reports of older runs still show the warning.
