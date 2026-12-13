# Azure reference

Verify service availability and pricing for the chosen region against official Azure pages before recommending. This table is a starting point, not a source of truth.

| Need | Default choice | Use instead when | Notes |
|---|---|---|---|
| Web/API container | Azure Container Apps | App Service (containers) for classic web apps; AKS only with written justification | Scale to zero in dev; max replicas set |
| Batch/jobs | Container Apps jobs | Azure Functions for event-driven work | |
| Registry | Azure Container Registry, admin user disabled | | Pull via managed identity |
| Relational DB | Azure Database for PostgreSQL Flexible Server, private access (VNet) | | Microsoft Entra authentication where possible |
| Document/key-value | Cosmos DB | | |
| Object storage | Storage account, shared-key access disabled, public blob access disabled | | |
| Secrets | Key Vault with RBAC authorization | | Reference from Container Apps as secrets via managed identity |
| Identity | User-assigned managed identity per app | | Least-privilege role assignments scoped to resource or resource group |
| Network | VNet-integrated Container Apps environment; private endpoints for data stores | | |
| Logs | Log Analytics workspace, retention set | | |
| Metrics/alarms | Azure Monitor alerts on HTTP 5xx, response time, replica restarts | | |
| Budget | `azurerm_consumption_budget_resource_group` (or subscription) per env | | |
| GPU | Container Apps serverless GPU, where available in the region | AKS GPU node pools or Azure ML with justification | Check regional availability |
| OIDC | Federated identity credential on the managed identity (create in bootstrap) | | See github-actions.md |

Identity check for deploy: `az account show --query "{id:id,name:name,user:user.name}"`.
