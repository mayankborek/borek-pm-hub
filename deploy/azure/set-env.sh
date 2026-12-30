#!/bin/bash
# Sets settings of the main instance (container app "api" + migration job) from an env file or
# from NAME=value arguments. Secrets go to Key Vault, never into the app configuration.
#
#   az login                                      (an account with access to borek-pm-hub)
#   bash deploy/azure/set-env.sh --file env.live  (lines NAME=value; # comments and empty lines skipped)
#   bash deploy/azure/set-env.sh MAIL_MODE=graph MAIL_SENDER=no-reply@example.com
#
# Never commit the env file. After the change the migration job runs once (it creates the
# bootstrap accounts) and the app restarts with a new revision.
set -euo pipefail
export MSYS_NO_PATHCONV=1

RG=borek-pm-hub
APP=borek-pm-hub
JOB=borek-pm-hub-migrate
VAULT=borek-pm-hub-kv
SUBSCRIPTION=66f64f11-44f9-4e7e-bdbc-c3f40c7a1ea3

# Values stored in Key Vault and referenced as secrets.
SECRET_NAMES=" SECRET_KEY MAIL_CLIENT_SECRET AI_API_KEY ANTHROPIC_API_KEY OPENAI_API_KEY BOOTSTRAP_BREAKGLASS_PASSWORD BOOTSTRAP_ADMIN_PASSWORD "
# Managed by the infrastructure (database, ports of Docker Compose): refused here.
MANAGED_NAMES=" DATABASE_URL POSTGRES_PASSWORD API_PORT WEB_PORT AUTH_MODE ENVIRONMENT "

az account set --subscription "$SUBSCRIPTION"

pairs=()
if [ "${1:-}" = "--file" ]; then
  [ -f "${2:-}" ] || { echo "File not found: ${2:-}" >&2; exit 1; }
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in ''|'#'*) continue ;; esac
    pairs+=("$line")
  done < "$2"
else
  pairs=("$@")
fi
[ ${#pairs[@]} -gt 0 ] || { sed -n '2,10p' "$0"; exit 1; }

uami=$(az identity show -g "$RG" -n borek-pm-hub-runtime --query id -o tsv | tr -d '\r')
plain=(); secret_refs=(); secret_env=()
for pair in "${pairs[@]}"; do
  name="${pair%%=*}"; value="${pair#*=}"
  value="${value%\"}"; value="${value#\"}"
  [[ "$name" =~ ^[A-Z][A-Z0-9_]*$ ]] || { echo "Skipped (not NAME=value): $name" >&2; continue; }
  if [[ "$MANAGED_NAMES" == *" $name "* ]]; then echo "Skipped $name: managed by the infrastructure"; continue; fi
  if [[ "$SECRET_NAMES" == *" $name "* ]]; then
    [ -n "$value" ] || { echo "Skipped $name: empty secret"; continue; }
    sname=$(echo "$name" | tr 'A-Z_' 'a-z-')
    az keyvault secret set --vault-name "$VAULT" -n "$sname" --value "$value" -o none
    secret_refs+=("$sname=keyvaultref:https://$VAULT.vault.azure.net/secrets/$sname,identityref:$uami")
    secret_env+=("$name=secretref:$sname")
    echo "Secret  $name -> Key Vault $sname"
  else
    plain+=("$name=$value")
    echo "Setting $name"
  fi
done

if [ ${#secret_refs[@]} -gt 0 ]; then
  az containerapp secret set -g "$RG" -n "$APP" --secrets "${secret_refs[@]}" -o none
  az containerapp job secret set -g "$RG" -n "$JOB" --secrets "${secret_refs[@]}" -o none
fi
all_env=("${plain[@]}" "${secret_env[@]}")
[ ${#all_env[@]} -gt 0 ] || { echo "Nothing to set."; exit 0; }

az containerapp job update -g "$RG" -n "$JOB" --container-name migrate --set-env-vars "${all_env[@]}" -o none
execution=$(az containerapp job start -g "$RG" -n "$JOB" --query name -o tsv | tr -d '\r')
echo "Migration job: $execution"
for i in $(seq 1 60); do
  status=$(az containerapp job execution show -g "$RG" -n "$JOB" --job-execution-name "$execution" \
    --query properties.status -o tsv | tr -d '\r')
  case "$status" in
    Succeeded) break ;;
    Failed|Stopped|Degraded) echo "Migration job $status: check its logs in the portal" >&2; exit 1 ;;
  esac
  sleep 10
done

az containerapp update -g "$RG" -n "$APP" --container-name api --set-env-vars "${all_env[@]}" -o none
revision=$(az containerapp show -g "$RG" -n "$APP" --query properties.latestRevisionName -o tsv | tr -d '\r')
for i in $(seq 1 60); do
  health=$(az containerapp revision show -g "$RG" -n "$APP" --revision "$revision" \
    --query properties.healthState -o tsv | tr -d '\r')
  [ "$health" = "Healthy" ] && { echo "Done: $revision is healthy."; exit 0; }
  [ "$health" = "Unhealthy" ] && { echo "$revision is unhealthy: a value is probably wrong (see the api logs)" >&2; exit 1; }
  sleep 10
done
echo "Revision $revision did not become healthy in time" >&2
exit 1
