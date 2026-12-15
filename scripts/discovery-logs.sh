#!/usr/bin/env bash
# Reads Discovery's application logs from the Log Analytics workspaces in the
# managed resource groups of the workspace and the supercomputer.
#
# Those workspaces sit behind Discovery's network security perimeter, which
# rejects queries from outside Azure. The script adds a temporary inbound rule
# for this machine's public IP, runs the queries, and always removes the rule.
set -Eeuo pipefail

usage() {
	cat <<'EOF'
Usage: bash scripts/discovery-logs.sh [options] [CORRELATION_ID]

With a correlation ID, prints every log row that mentions it. Without one,
prints errors and warnings. Always prints row counts per table first, so an
empty result can be told apart from a log pipeline that isn't collecting.

Options:
  --env NAME        azd environment (default: the azd default environment)
  --since DURATION  KQL timespan to search, e.g. 2h, 1d, 7d (default: 1d)
  --target NAME     workspace, supercomputer or all (default: all)
  --ip ADDRESS      public IPv4 to allow (default: detected)
  --keep-minutes N  hard limit for the temporary rule (default: 15)
  -h, --help        show this help

Needs: az (signed in, with Reader on the managed resource groups, Log
Analytics Reader on their workspaces, and Network Contributor on their
network security perimeters), curl and python3.
EOF
}

environment=""
since="1d"
target="all"
address=""
keep_minutes=15
correlation_id=""

while [[ $# -gt 0 ]]; do
	case "$1" in
		--env) environment=${2:?--env needs a value}; shift 2 ;;
		--since) since=${2:?--since needs a value}; shift 2 ;;
		--target) target=${2:?--target needs a value}; shift 2 ;;
		--ip) address=${2:?--ip needs a value}; shift 2 ;;
		--keep-minutes) keep_minutes=${2:?--keep-minutes needs a value}; shift 2 ;;
		-h | --help) usage; exit 0 ;;
		-*) printf 'Unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
		*) [[ -z $correlation_id ]] || { printf 'Only one correlation ID is accepted\n' >&2; exit 2; }
			correlation_id=$1; shift ;;
	esac
done

# Values are interpolated into KQL and resource names, so they are validated strictly.
[[ $since =~ ^[0-9]{1,4}[mhd]$ ]] || { printf -- '--since must look like 30m, 2h or 7d\n' >&2; exit 2; }
[[ $target =~ ^(workspace|supercomputer|all)$ ]] || { printf -- '--target must be workspace, supercomputer or all\n' >&2; exit 2; }
[[ $keep_minutes =~ ^[0-9]{1,2}$ && $keep_minutes -ge 1 && $keep_minutes -le 60 ]] \
	|| { printf -- '--keep-minutes must be between 1 and 60\n' >&2; exit 2; }
[[ -z $correlation_id || $correlation_id =~ ^[A-Za-z0-9-]{8,64}$ ]] \
	|| { printf 'The correlation ID must be 8-64 letters, digits or hyphens\n' >&2; exit 2; }

repository=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ -z $environment ]]; then
	environment=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["defaultEnvironment"])' \
		"$repository/.azure/config.json")
fi
env_file="$repository/.azure/$environment/.env"
[[ -f $env_file ]] || { printf 'No azd environment file at %s\n' "$env_file" >&2; exit 1; }

env_value() {
	sed -n -E "s/^$1=\"?([^\"]*)\"?$/\1/p" "$env_file" | head -n 1
}

declare -A discovery_ids=(
	[workspace]=$(env_value DISCOVERY_WORKSPACE_ID)
	[supercomputer]=$(env_value DISCOVERY_SUPERCOMPUTER_ID)
)
declare -A tables=(
	[workspace]="DiscoveryLogs_CL, DiscoveryCogLoopLogs_CL"
	[supercomputer]="DiscoveryToolLogs_CL, DiscoveryBookshelfLogs_CL, KubeEvents_CL, SystemContainerLogs_CL"
)

if [[ -z $address ]]; then
	address=$(curl -fsS --max-time 10 https://api.ipify.org)
fi
[[ $address =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || { printf 'Not an IPv4 address: %s\n' "$address" >&2; exit 2; }

api="2024-07-01"
rule_name="temp-logs-$(date -u +%Y%m%d%H%M%S)"
created_rules=()

# shellcheck disable=SC2329 # invoked from the EXIT trap
remove_rules() {
	local rule
	for rule in "${created_rules[@]}"; do
		if az rest --method delete --url "https://management.azure.com$rule?api-version=$api" --output none 2>/dev/null; then
			printf 'Removed temporary perimeter rule %s\n' "${rule##*/}" >&2
		else
			printf 'WARNING: could not remove %s; delete it by hand:\n  az rest --method delete --url "https://management.azure.com%s?api-version=%s"\n' \
				"${rule##*/}" "$rule" "$api" >&2
		fi
	done
	created_rules=()
}
trap remove_rules EXIT
trap 'exit 130' INT TERM

managed_group() {
	az group list --query "[?managedBy && to_string(managedBy) == '$1'].name | [0]" -o tsv
}

allow_address() {
	local group=$1 perimeter profile rule
	perimeter=$(az resource list -g "$group" --resource-type Microsoft.Network/networkSecurityPerimeters --query "[0].id" -o tsv)
	[[ -n $perimeter ]] || return 0
	profile=$(az rest --method get --url "https://management.azure.com$perimeter/profiles?api-version=$api" \
		--query "value[?name=='default'].name | [0]" -o tsv)
	[[ -n $profile ]] || { printf 'No default profile in %s\n' "${perimeter##*/}" >&2; return 1; }
	rule="$perimeter/profiles/$profile/accessRules/$rule_name"
	az rest --method put --url "https://management.azure.com$rule?api-version=$api" --output none \
		--body "{\"properties\":{\"direction\":\"Inbound\",\"addressPrefixes\":[\"$address/32\"]}}"
	created_rules+=("$rule")
	printf 'Allowed %s through %s until the script ends (at most %s min)\n' "$address" "${perimeter##*/}" "$keep_minutes" >&2
}

run_query() {
	local workspace=$1 query=$2 deadline=$(( $(date +%s) + 300 )) output
	while :; do
		if output=$(az monitor log-analytics query -w "$workspace" --analytics-query "$query" -o table 2>&1); then
			printf '%s\n' "${output:-(no rows)}"
			return 0
		fi
		if [[ $output != *NspValidationFailed* || $(date +%s) -ge $deadline ]]; then
			printf '%s\n' "$output" >&2
			return 1
		fi
		sleep 20
	done
}

query_target() {
	local name=$1 group workspace filter result=0
	group=$(managed_group "${discovery_ids[$name]}")
	[[ -n $group ]] || { printf 'No managed resource group found for %s\n' "${discovery_ids[$name]}" >&2; return 1; }
	workspace=$(az resource list -g "$group" --resource-type Microsoft.OperationalInsights/workspaces --query "[0].id" -o tsv)
	[[ -n $workspace ]] || { printf 'No Log Analytics workspace in %s\n' "$group" >&2; return 1; }
	workspace=$(az monitor log-analytics workspace show --ids "$workspace" --query customerId -o tsv)
	allow_address "$group"

	printf '\n== %s (%s), last %s\n\nRows per table (all tables, to check that logs are being collected):\n' "$name" "$group" "$since"
	run_query "$workspace" "union withsource=LogTable *
		| where TimeGenerated > ago($since)
		| summarize Rows = count(), Newest = max(TimeGenerated) by LogTable" || result=1

	if [[ -n $correlation_id ]]; then
		filter="where * has '$correlation_id'"
	else
		filter="where tostring(column_ifexists('LogLevel', '')) in ('Error', 'Warning', 'Critical')
			or tostring(column_ifexists('Message', '')) has_any ('error', 'exception', 'timeout', 'timed out')"
	fi
	printf '\nMatching rows (newest first, messages cut at 500 characters):\n'
	run_query "$workspace" "union isfuzzy=true withsource=LogTable ${tables[$name]}
		| where TimeGenerated > ago($since)
		| $filter
		| extend Level = tostring(column_ifexists('LogLevel', '')),
			Correlation = tostring(column_ifexists('CorrelationId', '')),
			Text = substring(tostring(column_ifexists('Message', pack_all())), 0, 500)
		| project TimeGenerated, LogTable, Level, Correlation, Text
		| order by TimeGenerated desc
		| take 200" || result=1
	return $result
}

# Hard limit, so the rule never outlives an interrupted or hanging run. The
# watchdog detaches from stdout and stderr so that it never holds a pipe open.
( exec >/dev/null 2>&1; sleep $(( keep_minutes * 60 )) & wait_pid=$!; trap 'kill $wait_pid' TERM; wait $wait_pid && kill -TERM $$ ) &
watchdog=$!
trap 'kill $watchdog 2>/dev/null; remove_rules' EXIT

status=0
for name in workspace supercomputer; do
	if [[ $target == all || $target == "$name" ]]; then
		query_target "$name" || status=1
	fi
done
exit $status
