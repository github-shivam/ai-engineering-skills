# Terraform rules for devsecops

## Layout
```
infra/terraform/
  bootstrap/            # state storage (+ OIDC for CI); applied once per target by devsecops-deploy --bootstrap
  modules/<component>/  # reusable, no provider or backend blocks
  envs/dev/             # one root module and one state per environment
  envs/stage/
  envs/prod/
```
Environments never share state, credentials, OIDC roles or budgets. Each env has its own account/project/subscription where the user can provide one; otherwise separate resource groups/projects with a written risk note.

## versions.tf
```hcl
terraform {
  required_version = ">= 1.10, < 2.0"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> <major>.<minor>" }  # look up the current major; never guess
  }
}
```
Commit `.terraform.lock.hcl`, generated with
`terraform providers lock -platform=linux_amd64 -platform=darwin_arm64 -platform=windows_amd64`.

## Backends (one per env)
| Cloud | Backend | Required settings | Bucket/account settings (in bootstrap) |
|---|---|---|---|
| AWS | `s3` | `key = "<app>/<env>/terraform.tfstate"`, `encrypt = true`, `use_lockfile = true` (Terraform ≥ 1.10; older versions use a DynamoDB lock table) | versioning on, SSE-KMS, block all public access, bucket policy limited to the env's deploy role |
| GCP | `gcs` | `prefix = "<app>/<env>"` (locking is built in) | versioning on, uniform bucket-level access, public access prevention enforced |
| Azure | `azurerm` | `key = "<app>-<env>.tfstate"`, `use_azuread_auth = true` (locking via blob lease) | blob versioning and soft delete on, shared-key access disabled, private endpoint if possible |

Use **partial backend configuration**: `backend.tf` declares only the backend type (for example `backend "s3" {}`); the account-specific values (bucket, key, region, `use_lockfile`/container names) go in `backend.<env>.hcl`, which is git-ignored and written by `devsecops-deploy --bootstrap` from the bootstrap module's `state_backend` output. Treat the state file as secret: it can contain generated passwords and keys.

## Bootstrap module (`infra/terraform/bootstrap`)
- `backend "local" {}`; devsecops-deploy points it at a file in the user's state folder, outside the project.
- Inputs: `region`, `app`, `env`, `owner` (same names as the env tfvars, so it can read `<env>.tfvars`).
- Creates only: the state storage (bucket/storage account + container) with versioning, encryption, public access blocked and access limited to the caller and the env's deploy role; and, when CI deploys are generated, the OIDC provider and the env's deploy role/identity pinned to `repo:<owner>/<repo>:environment:<env>`.
- Output `state_backend` (not sensitive): a map of exactly the keys `backend.<env>.hcl` needs.

## Secrets
Order of preference:
1. No secret at all: workload identity / managed identity / IAM database auth.
2. Provider-managed secret: e.g. RDS `manage_master_user_password = true` (stored in Secrets Manager, not in state).
3. Write-only or ephemeral arguments where the Terraform and provider versions support them (check provider docs; Terraform 1.10 added ephemeral resources and 1.11 added write-only arguments).
4. Secret created outside Terraform in the secret manager; Terraform references it by name/ARN only.

Never: secret values in `*.tfvars`, `default =` on secret variables, secrets in outputs without `sensitive = true`, `random_password` without accepting that it lands in state.

## Required on every resource
- Tags/labels: `app`, `env`, `owner`, `managed-by = "terraform"` (use provider `default_tags` on AWS).
- Encryption at rest on (default keys acceptable for dev; customer-managed keys if compliance requires).
- `lifecycle { prevent_destroy = true }` on databases, buckets with data and key vaults in stage/prod.

## Provider and module allowlist for untrusted validation
`terraform init -backend=false` downloads providers (executable binaries) and modules. In untrusted mode run it only if every source is one of:
- `registry.terraform.io/hashicorp/{aws,google,google-beta,azurerm,azuread,random,null,archive,tls,time}`
- local module paths inside the project
- registry modules from the cloud vendors' official namespaces, pinned to an exact version

Anything else → `skipped` with the list of sources, and the user decides.

## Security checks Terraform must pass
- No security group / firewall rule with `0.0.0.0/0` or `::/0` except load balancer 80→443 redirect and 443.
- No public IPs on databases. No public buckets.
- IAM: no `"*"` action with `"*"` resource; no admin/owner roles for workloads.
- Logging enabled on load balancers and data stores where the platform supports it; log retention set (dev 30 days, prod per compliance).

## Deploy interface (required in every `envs/<env>` root module)

`devsecops-deploy` and the generated deploy workflows talk to the Terraform only through this interface. Generate it exactly.

```hcl
variable "image" {
  description = "Full image reference pinned by digest (registry/repo@sha256:...). Empty = foundation only, no running service."
  type        = string
  default     = ""
  validation {
    condition     = var.image == "" || can(regex("@sha256:[0-9a-f]{64}$", var.image))
    error_message = "image must be empty or pinned by digest (…@sha256:<64 hex>). Tags are not accepted."
  }
}

variable "compute" {
  description = "Where the app runs. Set by devsecops; changing it is a redesign, not a deploy."
  type        = string
  default     = "<chosen value>"
  validation {
    condition     = contains(["ecs-fargate", "lambda", "ecs-ec2", "eks", "cloud-run", "gke-autopilot", "container-apps", "app-service", "aks"], var.compute)
    error_message = "unsupported compute value"
  }
}

variable "migration_image" {
  description = "Image for the one-off migration job (digest-pinned or empty). Lets migrations run before the app switches."
  type        = string
  default     = ""
  validation {
    condition     = var.migration_image == "" || can(regex("@sha256:[0-9a-f]{64}$", var.migration_image))
    error_message = "migration_image must be empty or pinned by digest."
  }
}

variable "region" {
  type = string
  validation {
    condition     = length(var.region) > 0
    error_message = "region is required (set it in <env>.tfvars; it must match the target's region)."
  }
}

variable "cpu_architecture" {
  type    = string
  default = "<amd64 or arm64>"
  validation {
    condition     = contains(["amd64", "arm64"], var.cpu_architecture)
    error_message = "amd64 or arm64"
  }
}
```

Rules:
- Resources that run the app (ECS service + task definition, Lambda function, Cloud Run service, Container App, App Service, Kubernetes deployment) use `count = var.image == "" ? 0 : 1` (or `for_each` equivalent). Everything else (network, registry, data stores, secrets, IAM, logs, alarms, budget) is created regardless. This lets the first deploy create the registry before any image exists.
- The task/function/container platform architecture follows `var.cpu_architecture` (e.g. ECS `runtime_platform.cpu_architecture = "ARM64"` for arm64).
- Never reference an image by tag (`:latest`, `:v1`). Only `var.image` and `var.migration_image`.
- **Migration job** (only if devsecops found a migration tool): a one-off job that runs the migration command from `var.migration_image`, gated by `count = var.migration_image == "" ? 0 : 1`. Per compute: ECS task definition (also for `lambda`), Cloud Run job, Container Apps job (also for `app-service`), Kubernetes suspended CronJob (so `kubectl create job --from=cronjob/...` works).
- **Secrets:** create the secret containers (one per required secret, from devsecops' requirements), never their values. Grant the workload read access to exactly those secrets.
- **Dev registry:** allow deleting a registry that still holds images in `dev`/`sandbox` only (for example ECR `force_delete = true`), so `--destroy-dev` works. Never in stage/prod.
- **Lambda:** the Dockerfile uses an AWS Lambda base image for the runtime, or adds the Lambda runtime interface client.
- **One deployable image per environment.** Several services from one repo (API plus worker) are out of scope for this interface; say so and generate only the main service.

Required outputs:

| Output | Meaning |
|---|---|
| `registry_url` | Repository address without tag or digest (e.g. `<acct>.dkr.ecr.<region>.amazonaws.com/<app>`, `<region>-docker.pkg.dev/<project>/<repo>/<app>`, `<name>.azurecr.io/<app>`) |
| `compute` | `var.compute` |
| `cpu_architecture` | `var.cpu_architecture` |
| `current_image` | `var.image` (what this state has deployed; empty before the first app deploy) |
| `service_name` | Platform name of the running service/function (null when `image` is empty) |
| `health_url` | HTTPS URL of the health endpoint (null when `image` is empty) |
| `region` | `var.region` |
| `secret_ids` | List of secret identifiers (names/ARNs/IDs, never values) the app needs |
| `migration_job` | Name/ARN of the migration job, or null |
| `cluster_name` | ECS/EKS/GKE/AKS cluster name, or null |
| `resource_group` | Azure resource group, or null |
| `k8s_namespace` | Kubernetes namespace, or null |

None of these outputs may be marked `sensitive`, and none may contain a secret value: `tf_outputs.py` refuses sensitive interface outputs, and drops every output not in this list.

### Compute values

| Value | Cloud | Runs on | Typical fit |
|---|---|---|---|
| `ecs-fargate` | AWS | ECS tasks on Fargate behind an ALB | **AWS default** for web apps, APIs, workers |
| `lambda` | AWS | Lambda function from a container image (ECR), fronted by a function URL or API Gateway. The image must use an AWS Lambda base image or include the Lambda runtime interface client | Spiky or event-driven, short requests within Lambda's current limits (check AWS docs) |
| `ecs-ec2` | AWS | ECS tasks on an EC2 capacity provider (Auto Scaling group) | GPU, special instance types, or host-level needs. You also own instance patching via the AMI |
| `eks` | AWS | Kubernetes deployment on EKS | Only with written justification (existing Kubernetes platform, ecosystem need) |
| `cloud-run` | GCP | Cloud Run service | **GCP default**. Also GPU where the region supports it |
| `gke-autopilot` | GCP | Kubernetes on GKE Autopilot | Only with written justification |
| `container-apps` | Azure | Azure Container Apps | **Azure default** |
| `app-service` | Azure | App Service (Linux, container) | Classic web apps, teams already on App Service |
| `aks` | Azure | Kubernetes on AKS | Only with written justification |

Plain, unmanaged EC2 instances or VMs are not offered: they add patching, scaling and SSH access to operate. If a user insists, explain the trade-off and generate nothing for it until they confirm in writing.
