# AWS reference

Verify service availability and pricing for the chosen region against official AWS pages before recommending. This table is a starting point, not a source of truth.

| Need | Default choice | Use instead when | Notes |
|---|---|---|---|
| Web/API container | ECS on Fargate behind an ALB | Lambda (container image) for spiky or event-driven work under its time limit | App Runner: check current availability and status for new customers before recommending it |
| Batch/jobs | ECS scheduled tasks, or Lambda + EventBridge | AWS Batch for heavy queues | |
| Kubernetes | Only with written justification | EKS when the team already runs Kubernetes or needs its ecosystem | Adds control-plane cost and operations effort |
| Registry | ECR, tag immutability on, scan on push | | Lifecycle policy to expire old untagged images |
| Relational DB | RDS PostgreSQL (dev: single-AZ small instance) | Aurora for high availability or scale | `manage_master_user_password = true`; private subnets only |
| Key-value | DynamoDB on-demand | | Point-in-time recovery on for stage/prod |
| Object storage | S3, block public access, SSE | | Versioning for data buckets |
| Secrets | Secrets Manager | SSM Parameter Store SecureString for low-volume config | Inject into ECS via task definition `secrets`, not env literals |
| Identity | Task role (app permissions) + task execution role (pull image, read secrets) | | Separate roles; least privilege |
| Network | VPC with private subnets for tasks and DB; ALB in public subnets | | NAT gateways are a common surprise cost; prefer VPC endpoints for ECR/S3/Secrets Manager/Logs in dev |
| Logs | CloudWatch Logs with retention set | | |
| Metrics/alarms | CloudWatch alarms on ALB 5xx, target response time, unhealthy hosts | | |
| Tracing | AWS Distro for OpenTelemetry | | |
| Budget | `aws_budgets_budget` per env with email/SNS notification | | |
| GPU | ECS on EC2 GPU instances | SageMaker endpoints only if managed model hosting is justified | |
| OIDC | IAM OIDC provider for `token.actions.githubusercontent.com` (create once in bootstrap) | | See github-actions.md |

Identity check for deploy: `aws sts get-caller-identity`. Refuse if the ARN ends in `:root`.
