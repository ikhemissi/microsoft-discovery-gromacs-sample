<div align="center">

# Molecular dynamics on Microsoft Discovery, deployed with Terraform and azd

**Provision a complete Microsoft Discovery environment, then run an educational lysozyme-in-water simulation with a GROMACS tool, a research agent and a Bookshelf knowledge base, then share the results as HTML and PDF reports.**

[![IaC: Terraform](https://img.shields.io/badge/IaC-Terraform-623CE4?style=flat-square&logo=terraform)](infra)
[![Deploy: azd](https://img.shields.io/badge/deploy-azd-0078D4?style=flat-square)](azure.yaml)
[![azd extension: Discovery](https://img.shields.io/badge/azd%20extension-Discovery%200.5.0-555555?style=flat-square)](https://github.com/ikhemissi/azd-microsoft-discovery)

[**Quick start**](#quick-start) · [**Reports**](#7-render-a-report) · [**Documentation**](#documentation) · [**Tests**](#tests) · [**Clean up**](#clean-up)

</div>

![Architecture: this repository provisions Discovery with Terraform and deploys a GROMACS tool, a report tool, a Bookshelf knowledge base and a researcher agent with azd](docs/architecture.svg)

## What it shows

One repository deploys a complete Microsoft Discovery environment, from the
network to the agent:

| Discovery part | In this sample |
| --- | --- |
| **Infrastructure** | Terraform translation of the official [Discovery deployment quickstart](https://github.com/Azure/azure-quickstart-templates/tree/9a286202372ff9a9a4f4465e1ef30d7b0f3650c6/quickstarts/microsoft.discovery/discovery-infra-deployment): network, identity, storage, container registry, workspace, project and chat model |
| **Supercomputer** | A CPU node pool for simulations and a memory-optimized node pool for indexing, both scaling to zero |
| **Tool** | [GROMACS](tools/gromacs/README.md) container image (CPU, plus a CUDA variant), built and registered by azd |
| **Storage assets** | A versioned [simulation protocol](experiments/lysozyme-water/README.md) (hand-written MDP files and structure) attached to conversations and mounted into the tool |
| **Bookshelf** | Knowledge base indexed from five open-access lysozyme papers in [knowledge/](knowledge/lysozyme-water) |
| **Agent** | A researcher agent that previews and runs the attached protocol with the GROMACS tool, and cites the knowledge base |
| **Reports** | A reusable [experiment-report](docs/reporting.md) tool that turns a run into a single-file HTML report and a PDF, driven by a versioned report profile, plus a [Discovery app skill](skills/render-experiment-report/SKILL.md) |

The [experiment](docs/experiment.md) is an educational baseline, not a validated formulation study.
Deployment uses the community [azd Discovery extension](https://github.com/ikhemissi/azd-microsoft-discovery),
and Terraform state lives in Blob Storage with Entra authentication (no keys or secrets).

| Path | Contents |
| --- | --- |
| [infra/](infra) | Terraform for all Azure and Discovery infrastructure |
| [azure.yaml](azure.yaml) | azd services: `simulation` and `report` (tools), `research` (knowledge base), `researcher` (agent), and the datasets to upload |
| [tools/gromacs/](tools/gromacs) | Tool images (CPU and GPU), the runner and its tests |
| [tools/report/](tools/report) | Report tool: generic engine with native GROMACS readers, its image and tests |
| [experiments/](experiments/lysozyme-water) | Versioned simulation protocols (MDP files, structure and checksums) and report profiles |
| [agents/](agents) | Researcher agent definition |
| [skills/](skills) | Copilot skill to render reports from the Discovery app |
| [knowledge/](knowledge/lysozyme-water) | Research papers, [sources and licenses](knowledge/lysozyme-water/sources.txt) |
| [docs/](docs) | Experiment, Discovery workflow and configuration guides |
| [scripts/](scripts) | [Diagnostics](docs/run-in-discovery.md#diagnostics) script that reads Discovery's logs; legacy deployment script, kept for reference only |

## Quick start

### 1. Prerequisites

- Complete the [official Discovery prerequisites](https://learn.microsoft.com/azure/microsoft-discovery/quickstart-infrastructure-portal#prerequisites): access, roles, provider registration and regional quota, including [Bookshelf quota](https://learn.microsoft.com/azure/microsoft-discovery/how-to-index-bookshelf-knowledgebase#prerequisites).
- Install [azd](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) ≥ 1.35, [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli), [Terraform](https://developer.hashicorp.com/terraform/install) ≥ 1.5 (tests checked with 1.15 and 1.17) and Docker or Podman.
- Run commands in Bash from the repository root.

### 2. Configure the environment

```bash
azd config set auth.useAzCliAuth true   # azd uses your Azure CLI login
az login

SUBSCRIPTION_ID="<subscription-id>"
LOCATION="uksouth"                      # eastus, swedencentral or uksouth
az account set --subscription "$SUBSCRIPTION_ID"

azd env new dev
azd env set AZURE_SUBSCRIPTION_ID "$SUBSCRIPTION_ID"
azd env set AZURE_LOCATION "$LOCATION"
```

### 3. Create the Terraform state storage

Skip to the last two commands if you already have a Blob container where you
have **Storage Blob Data Contributor**.

```bash
STATE_RESOURCE_GROUP="rg-gromacs-tfstate"
STATE_STORAGE_ACCOUNT="<globally-unique-name>"
STATE_CONTAINER="tfstate"

az group create --name "$STATE_RESOURCE_GROUP" --location "$LOCATION"
STATE_ACCOUNT_ID=$(az storage account create \
	--name "$STATE_STORAGE_ACCOUNT" --resource-group "$STATE_RESOURCE_GROUP" \
	--location "$LOCATION" --sku Standard_LRS --kind StorageV2 \
	--https-only true --min-tls-version TLS1_2 \
	--allow-blob-public-access false --allow-shared-key-access false \
	--query id --output tsv)
az role assignment create \
	--assignee-object-id "$(az ad signed-in-user show --query id --output tsv)" \
	--assignee-principal-type User \
	--role "Storage Blob Data Contributor" --scope "$STATE_ACCOUNT_ID"
az storage container create --name "$STATE_CONTAINER" \
	--account-name "$STATE_STORAGE_ACCOUNT" --auth-mode login

azd env set RS_STORAGE_ACCOUNT "$STATE_STORAGE_ACCOUNT"
azd env set RS_CONTAINER_NAME "$STATE_CONTAINER"
```

Role assignments can take a few minutes to propagate, and the storage firewall
must allow your machine.

### 4. Install the azd Discovery extension

```bash
VERSION=0.5.0
azd extension install \
	"https://github.com/ikhemissi/azd-microsoft-discovery/releases/download/v${VERSION}/ikhemissi-azd-discovery_${VERSION}.zip"
azd discovery version
```

The extension is community-maintained, not officially supported by Microsoft.
See its [README](https://github.com/ikhemissi/azd-microsoft-discovery) for
updates and other platforms.

### 5. Provision and deploy

Provisioning creates billable resources. Review the preview first; optional
settings such as region, VM sizes and node counts are in
[docs/configuration.md](docs/configuration.md).

```bash
export AZD_CONTAINER_RUNTIME=podman   # only if using Podman instead of Docker

azd provision --preview
azd provision
```

The agent can only attach the knowledge base once it is indexed, so on a new
environment deploy in this order:

```bash
# Tools and knowledge base
azd deploy simulation
azd deploy report
azd discovery data upload lysozyme-water --dry-run
azd discovery data upload lysozyme-water --confirm
azd deploy research

# Index the papers (billable; runs on the indexing node pool)
azd env set DISCOVERY_INDEX_MIN_NODES 1 && azd provision
azd discovery index research
azd env set DISCOVERY_INDEX_MIN_NODES 0 && azd provision

# Agent, with the tool and knowledge base attached
azd deploy researcher

# Simulation protocol, attached to conversations that run simulations
azd discovery data upload lysozyme-water-protocol --dry-run
azd discovery data upload lysozyme-water-protocol --confirm

# Report profile, attached to conversations that render reports
azd discovery data upload lysozyme-water-report-profile --dry-run
azd discovery data upload lysozyme-water-report-profile --confirm
```

After the first indexing, `azd deploy --all` (or `azd up`) redeploys everything.
Rerunning a command after an interruption resumes it without duplicating work.

### 6. Try it

Open [Discovery Studio](https://studio.discovery.microsoft.com), select the
project, and ask the researcher agent, for example:

> According to the papers in the knowledge base, which structural measures do
> MD studies of hen egg-white lysozyme in water use to assess stability, and
> which does this sample's runner produce? Cite the papers.

The agent should search the knowledge base and cite the papers.

![The researcher agent listing the stability measures used in the knowledge base papers, with citations, and those the runner produces](docs/screenshots/knowledge-base-answer.png)

To run a simulation, start a conversation with the agent, attach the
`lysozyme-protocol-v1` storage asset, and ask:

> Run the attached lysozyme-in-water protocol as a technical smoke test with the
> default seed. Show me the protocol version and its stage parameters first.

![The agent's preview of protocol v1 with the parameters of each stage](docs/screenshots/protocol-preview.png)

The agent reads the MDP files, summarizes the protocol and asks for
confirmation before submitting the billable job. On the default simulation node
pool (`Standard_D4s_v6`, 4 vCPUs, with the tool using 2 CPU threads), the smoke
profile took 3.5 minutes; it is a technical check, not a scientific result. Ask
for the full `run` profile to run the protocol as written; on the same node it
took 42 minutes:

![Backbone RMSD, radius of gyration, temperature and density over 100 ps of production](docs/production-analysis.svg)

See [the results](docs/experiment.md#results) and [Run in Discovery](docs/run-in-discovery.md)
for what to check afterwards and for troubleshooting.

### 7. Render a report

The [experiment-report tool](docs/reporting.md) turns a run into a single-file
`report.html` and a `report.pdf` for scientists. In the conversation that ran
the simulation, attach the `lysozyme-report-v1` asset (the report profile) and
ask:

> Render a report of this run with the attached report profile.

The agent asks for confirmation twice: once to analyse the run (checksums,
metrics, charts), then once to build the report with its findings. The tool
computes every number; the agent's findings can only refer to those values, so
they can't misquote them. Reports open with the run outcome and any problems
found in the outputs. These screenshots come from the report of the full 100 ps
run that the agent ran in Discovery:

![The report summary of the full run: run verified with 13 checksums, GROMACS version, stages and 300 ps of simulated time](docs/screenshots/report-summary.png)

The findings come next, followed by the charts and metrics:

![The report's findings, with values filled in by the tool, and the backbone RMSD chart with its metrics](docs/screenshots/report-findings.png)

GROMACS outputs are read natively: stage parameters from the MDP files,
performance from the logs, and energy terms from the EDR files:

![Potential energy, temperature, pressure and density across the NVT, NPT and production stages](docs/screenshots/report-energy.png)

The tool is generic: other experiments reuse it with their own report profile,
and the [render-experiment-report skill](skills/render-experiment-report/SKILL.md)
drives it from the Discovery app. See [Reports](docs/reporting.md).

## Documentation

| Guide | Read it to |
| --- | --- |
| [The experiment](docs/experiment.md) | Understand the scientific question, assumptions and limits, and the glycerol follow-up |
| [Simulation protocols](experiments/lysozyme-water/README.md) | See how the MDP files are written, reviewed and versioned, and publish a new version |
| [GROMACS tool](tools/gromacs/README.md) | Build the images, run locally on CPU or GPU, read the outputs, and see what was validated |
| [Run in Discovery](docs/run-in-discovery.md) | Understand the deployed tool and agent, run a simulation and troubleshoot |
| [Reports](docs/reporting.md) | Render a run as HTML and PDF, write a report profile for another experiment, and render locally |
| [Configuration](docs/configuration.md) | Change regions, VM sizes, node counts and permissions |

## Tests

Offline tests need no Azure credentials:

```bash
terraform -chdir=infra init -backend=false
terraform -chdir=infra fmt -check -recursive
terraform -chdir=infra validate
terraform -chdir=infra test
bash tools/gromacs/test.sh experiments/lysozyme-water/v1   # runner safeguards, mocked GROMACS
uv run --project tools/report pytest                        # report engine (rendering tests need Quarto)
bash tools/report/test.sh                                   # all report tests in the tool image, offline
uv run --no-project --with pytest --with-requirements scripts/requirements.txt python -m pytest -q scripts/test_deploy_discovery.py
```

Continuous integration: [`.github/workflows/ci.yml`](.github/workflows/ci.yml) runs these checks on every pull request and push to `main`, without Azure credentials.

After provisioning, `azd discovery plan --output json` compares the
configuration with the deployed environment.

## Clean up

**Back up any simulation outputs first**, then delete the environment:

```bash
azd down
```

The Terraform state storage is not deleted; remove it when no environment uses it.

## Learn more

- [azd Discovery extension](https://github.com/ikhemissi/azd-microsoft-discovery)
- [Microsoft Discovery documentation](https://learn.microsoft.com/azure/microsoft-discovery/)
- [Microsoft's Discovery agents and tools, including GROMACS](https://github.com/microsoft/discovery)
- [Bookshelf and knowledge bases](https://learn.microsoft.com/azure/microsoft-discovery/concept-bookshelf-knowledge-bases)
- [Use Terraform with azd](https://learn.microsoft.com/azure/developer/azure-developer-cli/use-terraform-for-azd)

## License

The code and documentation are under the [MIT License](LICENSE). Third-party
content keeps its own license: the research papers in [knowledge/](knowledge/lysozyme-water/sources.txt)
are CC BY 4.0, GROMACS (installed in the tool images) is LGPL 2.1 or later, and
the 1AKI structure from the [Protein Data Bank](https://www.rcsb.org/structure/1AKI) is CC0 1.0.
