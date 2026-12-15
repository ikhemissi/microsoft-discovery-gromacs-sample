---
name: render-experiment-report
description: |
  Render the results of a completed Microsoft Discovery experiment run as a
  single-file HTML report and a PDF, with the experiment-report tool and a
  versioned report profile. Works for any experiment that has a report
  profile; GROMACS outputs are supported natively. WHEN: experiment report,
  run report, report the results, render results, results PDF, results HTML,
  summarise a simulation run, share run results with scientists.
license: MIT
metadata:
  version: "1"
  category: "Cross-domain"
  subfield: "Experiment reporting"
---

# render-experiment-report

Turns a completed run's output folder into `report.pdf` and `report.html` for
scientists. The experiment-report tool computes every number and chart; you
choose the run and the profile, write the findings, and check the result.

## Rules

- Never compute, round or restate a number yourself. Findings state numbers
  only through `[[ key ]]` placeholders listed in the analysis's `values.md`.
  The build rejects other decimals, quantities with units, raw HTML, images,
  code blocks, Quarto shortcodes and non-https links.
- Never write or edit a report profile or a run's outputs. A missing or wrong
  profile is a blocker: ask for the reviewed profile asset.
- Every tool call is a billable job: state the run, the profile and the new
  output folder, and get the user's confirmation first.
- Report failed or incomplete runs plainly. The report says so in its summary;
  never present it as a successful run.
- Don't guess Discovery MCP tool names: list the Discovery MCP server's tools
  and use the ones that invoke agents or submit tool runs.

## Inputs

| Input | Example |
| --- | --- |
| Run output folder | the `discoveryoutputs` folder of a completed GROMACS run |
| Report profile asset | `lysozyme-report-v1` (contains `report.yaml`) |
| Agent bound to the tool (optional) | `lysozyme-water-gromacs` |

## Path A: ask the experiment's agent (preferred)

When the experiment's agent binds the experiment-report tool, invoke it through
the Discovery MCP server with the run folder and the profile asset attached:

> Render a report of run RUN_FOLDER with the attached report profile. Analyse
> first, show me the run outcome, problems and values, then write the findings
> and build the report.

The agent follows its own instructions (analyse, findings, build, verify,
share). Relay its confirmation requests to the user; don't answer them yourself.

## Path B: submit the tool directly

1. **Analyse.** Submit an experiment-report run with input mounts
   `RUN_URI/` at `/input/run` and `PROFILE_URI/` at `/input/profile`, an output
   mount at `/output`, and a script that runs:

   ```bash
   experiment-report analyse --run /input/run --profile /input/profile/report.yaml --output /output/analysis-NAME
   ```

2. **Read** `facts.json` (`run.outcome`, `problems`) and `values.md`.
3. **Write findings** for scientists, in Markdown: what was run, what the
   values show and what they don't, with `[[ key ]]` placeholders and figure
   references such as `@fig-rmsd`. Cite knowledge-base papers by author and year.
4. **Build.** Mount the analysis folder at `/input/analysis`, have the script
   write the findings to `/tmp/findings.md`, and run:

   ```bash
   experiment-report build --analysis /input/analysis --output /output/report-NAME --findings /tmp/findings.md
   ```

   To check findings without rendering, run
   `experiment-report check-findings --analysis /input/analysis --findings /tmp/findings.md`.
5. **Verify** `sha256sum --check --strict report-SHA256SUMS` in the report
   folder, then download `report.pdf` and `report.html` and open them in the
   editor.

## Path C: run outputs on this machine

With the tool image and a local copy of the run (for example
`tools/gromacs/results/RUN`), render without Discovery, offline:

```bash
podman run --rm --network=none \
  -v "$PWD/tools/gromacs/results/RUN:/input/run:ro,Z" \
  -v "$PWD/experiments/lysozyme-water/report/v1:/input/profile:ro,Z" \
  -v "$PWD/reports:/output:Z" \
  experiment-report:discovery \
  experiment-report render --run /input/run --profile /input/profile/report.yaml --output /output/report-RUN
```

## Done when

- `report.pdf` and `report.html` exist and `report-SHA256SUMS` verifies.
- You read the PDF: the summary states the run outcome, the problems are
  listed, every finding's number came from a placeholder, and the Limits
  section is present.
- You told the user where the files are and what the run does and doesn't show.
