# Run the experiment in Microsoft Discovery

The [quick start](../README.md#quick-start) provisions the infrastructure with
Terraform; the [azd Discovery extension](https://github.com/ikhemissi/azd-microsoft-discovery)
then builds the image, registers the tool and agent, indexes the papers and
uploads the protocol. This page explains what gets deployed and how to run a
simulation.

## Tool

[tool.cpu.yaml](../tools/gromacs/tool.cpu.yaml) and [tool.gpu.yaml](../tools/gromacs/tool.gpu.yaml)
follow the [upstream GROMACS tool format](https://github.com/microsoft/discovery/tree/ddecc27bba4e3dec2a47f7f9a3c4f143a0c89b6d/agents/gromacs).
Both request two CPUs, and respectively zero or one GPU. azd deploys the CPU
tool, built from the `discovery` target of the [Dockerfile](../tools/gromacs/Dockerfile):
GROMACS, Python and the runner, with `GROMACS_ACCELERATION` set in the image.

Discovery runs the agent's Python script with `python3`, captures its output in
`logs.out` and preserves its exit code. The tool description tells the agent to
call only the packaged runner. These instructions guide generated code; they are
not a security boundary.

## Agent

![The lysozyme-water-gromacs agent in Discovery Studio: model, instructions, plan confirmation, the CPU tool with confirmation, and the bookshelf](screenshots/agent-definition.png)

[agent.yaml](../agents/lysozyme-water-gromacs/agent.yaml) defines a prompt agent
based on the [upstream GROMACS agent](https://github.com/microsoft/discovery/blob/main/agents/gromacs/agent.yaml),
using this sample's runner instead of the upstream `gromacs_utils` library. It:

- previews the attached protocol's version and per-stage parameters, and never
  edits MDP files;
- asks for confirmation before every billable job (`humanInTheLoop` and tool
  `confirmation` are both enabled);
- writes each attempt to a new output directory and never retries automatically;
- reports success only with a completed runner status, passing output checksums
  and the expected result files;
- renders reports of runs with the [report tool](reporting.md), stating numbers
  only through computed values;
- cites the knowledge base for scientific context.

azd resolves the two placeholders at deployment:

| Placeholder | Value |
| --- | --- |
| `{{CHAT-MODEL}}` | The chat model deployment, from `DISCOVERY_CHAT_MODEL_DEPLOYMENT_NAME` |
| `{{gromacsToolId}}` | Resource ID of the registered `lysozyme-water-cpu` tool |
| `{{reportToolId}}` | Resource ID of the registered `experiment-report` tool |

The agent binds two tools: the CPU simulation tool and the
[report tool](reporting.md). The GPU tool needs the GPU image and a GPU node
pool, which this deployment doesn't create.

## Knowledge base

The `lysozyme-water-research` knowledge base indexes five open-access papers from
[knowledge/lysozyme-water](../knowledge/lysozyme-water/sources.txt). The agent
searches it to put results in context and cites the papers it uses.

![The lysozyme-water-research knowledge base in Discovery Studio: the papers and a succeeded indexing status](screenshots/knowledge-base.png)

## Run a simulation

1. Run the [smoke profile locally](../tools/gromacs/README.md#run-locally) and
   review the [scientific assumptions](experiment.md#inputs-and-assumptions).
2. Upload the protocol (after a `--dry-run`). It lands in the
   `lysozyme-protocol-v1` storage asset:

   ```bash
   azd discovery data upload lysozyme-water-protocol --confirm
   ```

3. In [Discovery Studio](https://studio.discovery.microsoft.com), start a
   conversation with the agent, attach `lysozyme-protocol-v1`, and ask:

   > Run the attached lysozyme-in-water protocol as a technical smoke test with the
   > default seed. Show me the protocol version and its stage parameters first.

   For the protocol as written, ask for the full `run` profile instead.

   ![The protocol asset attached to a new conversation with the researcher agent](screenshots/attach-protocol.png)

   The agent reads the MDP files and summarizes each stage:

   ![The agent's preview of protocol v1: time step, steps, duration, temperature and pressure coupling, and restraints for each stage](screenshots/protocol-preview.png)

   It then states exactly what it will run and asks you to confirm:

   ![The agent's run plan: protocol version, profile, seed, threads, input and output](screenshots/run-plan.png)

4. Review the generated script in the permission prompt, then select **Proceed**.
   On a `Standard_D4s_v6` node (4 vCPUs, with the tool using 2 CPU threads), the
   smoke profile took 3.5 minutes and the full `run` profile 42 minutes.

   ![Discovery's permission prompt showing the tool, the generated script and Proceed and Deny buttons](screenshots/confirm-run.png)
5. Check `run-status.txt` and the stage logs before asking for interpretation.
   A completed tool call alone is not proof of success. The agent reports the
   checks it ran, followed by the run metadata, stage parameters and analyses:

   ![The agent's completed response for the full run, listing the checks: subprocess success, completed status, output checksums and required outputs](screenshots/run-completed.png)

Outputs land in the project's `discoveryoutputs` container. To run another
protocol version, [publish it](../experiments/lysozyme-water/README.md#publishing-a-new-version)
and attach the new asset; the tool and agent don't change.

## Render a report

Attach the `lysozyme-report-v1` asset to the conversation and ask the agent to
render a report of the run. It runs the [experiment-report tool](reporting.md)
twice, with a confirmation each time: once to analyse the run, once to build
`report.html` and `report.pdf` with its findings. Upload the profile first:

```bash
azd discovery data upload lysozyme-water-report-profile --confirm
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| "An unexpected error occurred" with no logs | The Discovery-managed AKS cluster in the supercomputer's managed resource group may be stopped, for example by subscription automation. Start it with `az aks start`. |
| `PodFailure`: the requested command is not available | The tool command must start with the interpreter (`python3 ...`), as in the upstream tool. |
| The agent can't find the protocol | Attach the `lysozyme-protocol-v1` asset to the conversation, and check that the upload verified it. |
| The run reports `failed` | Read the stage log named in the error inside the run folder; never edit the MDPs to work around it. |
| An agent reports that `GetResourceContext` timed out | This built-in tool runs in Discovery's service, not in this sample. Retry in a new conversation; if it keeps failing, collect the diagnostics below and include them in a support request. |

## Diagnostics

Discovery writes application logs to a Log Analytics workspace in the managed
resource group of the workspace and of the supercomputer
([observability](https://learn.microsoft.com/azure/microsoft-discovery/concept-observability)).

| Logs | Table | What they show |
| --- | --- | --- |
| Workspace | `DiscoveryLogs_CL`, `DiscoveryCogLoopLogs_CL` | Agent invocations, tool calls and errors, with a `CorrelationId` per request |
| Supercomputer | `DiscoveryToolLogs_CL`, `KubeEvents_CL`, `SystemContainerLogs_CL` | Tool container output, scheduling and mount errors |
| Control plane | Azure activity log | Create, update and delete operations on Discovery resources |

### Get a correlation ID

Agents usually print one with a failure. Otherwise, in Discovery Studio, open
the browser's developer tools, select the **Network** tab, repeat the action,
and copy the `X-Ms-Correlation-Request-Id` response header of the failing
request.

### Read the logs

These Log Analytics workspaces sit behind the network security perimeter that
Discovery creates in each managed resource group, so queries from your
machine are rejected unless the perimeter admits your address.
[discovery-logs.sh](../scripts/discovery-logs.sh) adds a temporary inbound
rule for your public IP, runs the queries, and removes the rule when it ends
(after 15 minutes at most):

```bash
bash scripts/discovery-logs.sh <correlation-id>          # rows mentioning the ID, last day
bash scripts/discovery-logs.sh --since 7d                 # errors and warnings, last week
bash scripts/discovery-logs.sh --target supercomputer --since 2h
```

It first prints the row count of every table, which shows whether logs are
being collected at all. It needs Reader on the managed resource groups, Log
Analytics Reader on their workspaces and Network Contributor on their
perimeters. The perimeter belongs to Discovery's managed infrastructure: the
script only adds and removes its own rule, named `temp-logs-<timestamp>`.

Include the correlation IDs, the time range and the script's output in any
support request.
