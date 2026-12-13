# Cloud commands: registry, secrets, migrations, rollout

Sections: Registry (per cloud) · Secrets · Migrations · Rollout.

## Registry

`REGISTRY_URL` comes from `terraform output -raw registry_url`. `TAG` is the image tag (see SKILL.md, step 4). Credentials are always piped through stdin and never printed or written to `RUN`.

Use `docker`. If only `podman` is installed, the same commands work with `podman`.

### AWS (ECR)
`REGISTRY_URL` looks like `<account>.dkr.ecr.<region>.amazonaws.com/<repo>`. `REGISTRY_HOST` is the part before the first `/`; `REPO` is the part after it.

| Step | Command |
|---|---|
| Tag already pushed? | `aws ecr describe-images --region <region> --repository-name <REPO> --image-ids imageTag=<TAG> --query "imageDetails[0].imageDigest" --output text` (an `ImageNotFoundException` means no) |
| Log in | `aws ecr get-login-password --region <region> \| docker login --username AWS --password-stdin <REGISTRY_HOST>` |
| Push | `docker push <REGISTRY_URL>:<TAG>` |
| Digest from the registry | same command as "Tag already pushed?" → `sha256:...` |
| Registry scan result (if scan-on-push is on) | `aws ecr describe-image-scan-findings --region <region> --repository-name <REPO> --image-id imageTag=<TAG> --query "imageScanFindings.findingSeverityCounts"` |
| Log out | `docker logout <REGISTRY_HOST>` |

### GCP (Artifact Registry)
`REGISTRY_URL` looks like `<region>-docker.pkg.dev/<project>/<repository>/<image>`. `REGISTRY_HOST` is `<region>-docker.pkg.dev`.

| Step | Command |
|---|---|
| Tag already pushed? / digest | `gcloud artifacts docker images describe <REGISTRY_URL>:<TAG> --format="value(image_summary.digest)"` |
| Log in | `gcloud auth print-access-token \| docker login -u oauth2accesstoken --password-stdin https://<REGISTRY_HOST>` (does not change your gcloud or docker credential-helper settings) |
| Push | `docker push <REGISTRY_URL>:<TAG>` |
| Log out | `docker logout https://<REGISTRY_HOST>` |

### Azure (Container Registry)
`REGISTRY_URL` looks like `<name>.azurecr.io/<repo>`. `REGISTRY_NAME` is `<name>`.

| Step | Command |
|---|---|
| Tag already pushed? / digest | `az acr repository show --name <REGISTRY_NAME> --image <repo>:<TAG> --query digest -o tsv` |
| Log in | `az acr login --name <REGISTRY_NAME>` |
| Push | `docker push <REGISTRY_URL>:<TAG>` |
| Log out | `docker logout <name>.azurecr.io` |

## Rollout
Platform rollout check, per compute value.
Run after apply, before the smoke test. Stop waiting after 10 minutes and treat that as a failed deploy.

| Compute | Command |
|---|---|
| `ecs-fargate`, `ecs-ec2` | `aws ecs wait services-stable --region <region> --cluster <cluster> --services <service_name>` |
| `lambda` | `aws lambda wait function-updated-v2 --region <region> --function-name <service_name>` |
| `cloud-run` | `gcloud run services describe <service_name> --region <region> --format="value(status.latestReadyRevisionName,status.latestCreatedRevisionName)"`. The two must be equal |
| `container-apps` | `az containerapp show --name <service_name> --resource-group <rg> --query "properties.{running:runningStatus,latest:latestReadyRevisionName}"` |
| `app-service` | `az webapp show --name <service_name> --resource-group <rg> --query state` (must be `Running`) |
| `eks`, `gke-autopilot`, `aks` | `kubectl rollout status deployment/<service_name> --namespace <ns> --timeout=10m` (credentials obtained through the cloud CLI, never read from files) |

## Secrets
Check that each secret in `secret_ids` has a current value **without reading it**. Never use `get-secret-value`, `versions access`, `secret show --query value` or similar.

| Cloud | Has a current value? (metadata only) | How the user sets it, in their own terminal |
|---|---|---|
| AWS Secrets Manager | `aws secretsmanager list-secret-version-ids --secret-id <id> --query "length(Versions[?contains(VersionStages, 'AWSCURRENT')])"` → `1` | `aws secretsmanager put-secret-value --secret-id <id> --secret-string file://<path-to-file>` (then delete the file) |
| GCP Secret Manager | `gcloud secrets versions list <id> --filter="state=ENABLED" --limit=1 --format="value(name)"` → non-empty | `gcloud secrets versions add <id> --data-file=<path-to-file>` |
| Azure Key Vault | `az keyvault secret list-versions --vault-name <vault> --name <name> --query "length([?attributes.enabled])"` → `1` or more | `az keyvault secret set --vault-name <vault> --name <name> --file <path-to-file>` |

Tell the user to create the file with an editor (not `echo`, which leaves the value in shell history), and to delete it afterwards.

## Migrations
The migration job is defined by devsecops (`outputs.migration_job`). Run it once and wait for the result.

| Compute | Run and wait |
|---|---|
| `ecs-fargate`, `ecs-ec2` | `aws ecs run-task --cluster <cluster_name> --task-definition <migration_job> --launch-type FARGATE` (EC2: omit launch type) with the network configuration from the runbook, then `aws ecs wait tasks-stopped --cluster <cluster_name> --tasks <task arn>` and read `containers[0].exitCode` from `aws ecs describe-tasks` |
| `lambda` | Migrations run as an ECS Fargate task defined next to the function (Lambda's time limit makes it a poor fit); same commands as above |
| `cloud-run` | `gcloud run jobs execute <migration_job> --region <region> --wait` |
| `container-apps` | `az containerapp job start --name <migration_job> --resource-group <resource_group>`, then poll `az containerapp job execution list --name <migration_job> --resource-group <resource_group> --query "[0].properties.status"` until `Succeeded` or `Failed` |
| `app-service` | Runs as a Container Apps job defined next to the app; same as above |
| `eks`, `gke-autopilot`, `aks` | `kubectl -n <k8s_namespace> create job --from=cronjob/<migration_job> migrate-<tag>` then `kubectl -n <k8s_namespace> wait --for=condition=complete job/migrate-<tag> --timeout=15m` |

Show only the last 50 log lines of the job. Stop on a non-zero exit or a timeout.

## Notes
Check the exact flags against the CLI version installed (`--help`) before running; record the CLI version in the run log.
