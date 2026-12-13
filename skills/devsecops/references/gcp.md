# Google Cloud reference

Verify service availability and pricing for the chosen region against official Google Cloud pages before recommending. This table is a starting point, not a source of truth.

| Need | Default choice | Use instead when | Notes |
|---|---|---|---|
| Web/API container | Cloud Run service | GKE Autopilot only with written justification | Set min instances 0 in dev, max instances to cap cost |
| Batch/jobs | Cloud Run jobs + Cloud Scheduler | Batch for heavy queues | |
| Registry | Artifact Registry | | Cleanup policies for old images; vulnerability scanning on |
| Relational DB | Cloud SQL PostgreSQL, private IP | AlloyDB for high performance | Prefer IAM database authentication; otherwise password in Secret Manager |
| Document/key-value | Firestore | | |
| Object storage | Cloud Storage, uniform access, public access prevention | | |
| Secrets | Secret Manager | | Mount in Cloud Run as secret env var or volume; never plain env |
| Identity | Dedicated service account per service | | Never the default compute service account |
| Network | Direct VPC egress (or Serverless VPC Access connector) to reach private Cloud SQL | | Ingress `internal-and-cloud-load-balancing` when fronted by a load balancer |
| Logs | Cloud Logging, log bucket retention set | | |
| Metrics/alarms | Cloud Monitoring alert policies on 5xx ratio, latency, instance count | | |
| Budget | `google_billing_budget` per project with alert thresholds | | Needs billing account permissions; document who applies it |
| GPU | Cloud Run with GPU, where available in the region | GKE or Vertex AI with justification | Check regional availability |
| OIDC | Workload Identity Federation pool + provider (create in bootstrap) | | See github-actions.md |

Identity check for deploy: `gcloud config get-value account` and `gcloud config get-value project`.
