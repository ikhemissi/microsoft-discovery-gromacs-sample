# Experiment report tool

A Discovery tool that renders a completed run as a single-file `report.html`
and a `report.pdf`. It is generic: a versioned [report profile](../../docs/reporting.md#write-a-report-profile)
says which outputs to show. GROMACS outputs (MDP, mdrun logs, EDR, XVG) are
read natively. For how scientists and agents use it, see [Reports](../../docs/reporting.md).

## Layout

| Path | Contents |
| --- | --- |
| [experiment_report/readers/](experiment_report/readers) | Generic readers (XVG, CSV, TSV, key=value, checksums) and [GROMACS readers](experiment_report/readers/gromacs) |
| [experiment_report/profiles/](experiment_report/profiles) | Profile JSON Schema and the built-in `gromacs-md` base profile |
| [experiment_report/facts.py](experiment_report/facts.py) | `analyse`: reads the run, computes metrics, draws charts, writes `facts.json` |
| [experiment_report/findings.py](experiment_report/findings.py) | Checks findings and replaces their `[[ key ]]` placeholders |
| [experiment_report/render.py](experiment_report/render.py) | `build`: writes `report.qmd` and renders it with Quarto (HTML, and PDF with Typst) |
| [tool.yaml](tool.yaml) | Discovery tool definition |
| [Dockerfile](Dockerfile) | `discovery` target for Discovery, `test` target for the tests |
| [requirements.lock](requirements.lock) | Hashed Python dependencies, exported from [uv.lock](uv.lock) |

## Develop

```bash
uv run --project tools/report pytest          # engine tests; rendering tests are skipped without Quarto
bash tools/report/test.sh                     # all tests in the image, offline and read-only
```

After changing dependencies in [pyproject.toml](pyproject.toml), refresh the lock files:

```bash
cd tools/report
uv lock
uv export --no-dev --no-emit-project --format requirements-txt -o requirements.lock
```

The image pins Quarto 1.11.9 and verifies its download checksum; Quarto bundles
Pandoc and Typst, so rendering needs no network. To upgrade, change
`QUARTO_VERSION` and `QUARTO_SHA256` in the [Dockerfile](Dockerfile) from the
release's published digest.

## Run locally

```bash
podman build --target discovery -t experiment-report:discovery tools/report
mkdir -p reports
podman run --rm --network=none \
  -v "$PWD/tools/gromacs/results/RUN:/input/run:ro,Z" \
  -v "$PWD/experiments/lysozyme-water/report/v1:/input/profile:ro,Z" \
  -v "$PWD/reports:/output:Z" \
  experiment-report:discovery \
  experiment-report render --run /input/run --profile /input/profile/report.yaml --output /output/report-RUN
```

Add `--findings /output/findings.md` to include findings. Other commands:
`analyse`, `build`, `check-findings` and `validate` (see `experiment-report --help`).
