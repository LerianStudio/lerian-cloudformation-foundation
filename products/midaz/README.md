# Midaz on AWS

[Midaz](https://github.com/LerianStudio/midaz) is a ledger platform. This guide covers the AWS data services Midaz runs on, deployed with CloudFormation.

**Infrastructure components:** RDS PostgreSQL, DocumentDB, ElastiCache (Valkey/Redis), AmazonMQ (RabbitMQ, on by default), and an optional Amazon MSK (Kafka) cluster

## How Midaz gets deployed

```
┌────────────────────────┐   ┌──────────────────────┐   ┌────────────────────┐
│ foundation.yaml        │──▶│ infrastructure.yaml  │──▶│ Lerian console     │
│ VPC + EKS + agent      │   │ RDS, DocumentDB      │   │ agent installs     │
│ (agent enrolls with    │   │ ElastiCache          │   │ Midaz in-cluster   │
│  the control plane)    │   │ AmazonMQ             │   │                    │
└────────────────────────┘   └──────────────────────┘   └────────────────────┘
```

CloudFormation stops at the data services. Midaz itself is installed by the
Lerian control plane through the agent running in the cluster, so upgrades,
rollbacks, and values changes happen in the console rather than as stack
updates. Nothing in this repository installs a product chart.

To attach to a VPC and EKS cluster you already run, skip the foundation stack
and pass the `Existing*` parameters (`ExistingVpcId`, `ExistingClusterName`) to
`infrastructure.yaml`.

## Quick Start — One-Click Deploy

| Stack | Description | Deploy |
|-------|-------------|--------|
| **Foundation** | Shared VPC, EKS, and the Lerian agent | [![Launch][img]][foundation-sa-east-1] |
| **Infrastructure** | RDS, DocumentDB, ElastiCache, AmazonMQ (auto-imports from Foundation) | [![Launch][img]][midaz-infra-sa-east-1] |

[foundation-sa-east-1]: https://console.aws.amazon.com/cloudformation/home?region=sa-east-1#/stacks/quickcreate?templateURL=https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/foundation.yaml&stackName=lerian-foundation&param_MPS3BucketName=lerian-cloudformation-templates&param_MPS3BucketRegion=sa-east-1&param_MPS3KeyPrefix=releases/latest/&param_AvailabilityZone1=sa-east-1a&param_AvailabilityZone2=sa-east-1b&param_AvailabilityZone3=sa-east-1c
[midaz-infra-sa-east-1]: https://console.aws.amazon.com/cloudformation/home?region=sa-east-1#/stacks/quickcreate?templateURL=https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml&stackName=midaz-infra&param_MPS3BucketName=lerian-cloudformation-templates&param_MPS3BucketRegion=sa-east-1&param_MPS3KeyPrefix=releases/latest/

[img]: https://s3.amazonaws.com/cloudformation-examples/cloudformation-launch-stack.png

> **Required:** You must provide `RDSMasterUsername` and `DocumentDBMasterUsername` in the console, and `AmazonMQAdminUsername` unless `EnableAmazonMQ` is `false`.

<details>
<summary>Other Regions</summary>

**Infrastructure**

| Region | Launch |
|--------|--------|
| US East (N. Virginia) | [![Launch][img]][midaz-infra-us-east-1] |
| US West (Oregon) | [![Launch][img]][midaz-infra-us-west-2] |
| Europe (Ireland) | [![Launch][img]][midaz-infra-eu-west-1] |

[midaz-infra-us-east-1]: https://console.aws.amazon.com/cloudformation/home?region=us-east-1#/stacks/quickcreate?templateURL=https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml&stackName=midaz-infra&param_MPS3BucketName=lerian-cloudformation-templates&param_MPS3BucketRegion=sa-east-1&param_MPS3KeyPrefix=releases/latest/
[midaz-infra-us-west-2]: https://console.aws.amazon.com/cloudformation/home?region=us-west-2#/stacks/quickcreate?templateURL=https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml&stackName=midaz-infra&param_MPS3BucketName=lerian-cloudformation-templates&param_MPS3BucketRegion=sa-east-1&param_MPS3KeyPrefix=releases/latest/
[midaz-infra-eu-west-1]: https://console.aws.amazon.com/cloudformation/home?region=eu-west-1#/stacks/quickcreate?templateURL=https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml&stackName=midaz-infra&param_MPS3BucketName=lerian-cloudformation-templates&param_MPS3BucketRegion=sa-east-1&param_MPS3KeyPrefix=releases/latest/

The Foundation stack's launch links for other regions are in the
[main README](../../README.md).

</details>

## CLI Deploy

**Step 1 — Foundation** (shared VPC, EKS, and the agent). `EnrollmentToken` and
`ControlPlaneURL` come from the Lerian console; `AgentChartVersion` is the agent
chart version you intend to run. Omit all three to create the cluster without an
agent — nothing will be able to install products into it until you add one.

```bash
set +x # do not shell-trace the secret read or request-file creation
umask 077
REQUEST_FILE=$(mktemp)
trap 'unset ENROLLMENT_TOKEN; rm -f "$REQUEST_FILE"' EXIT
read -rsp 'Enrollment token: ' ENROLLMENT_TOKEN; printf '\n'
export ENROLLMENT_TOKEN
python3 - "$REQUEST_FILE" <<'PY'
import json, os, sys

request = {
    "StackName": "lerian-foundation",
    "TemplateURL": "https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/foundation.yaml",
    "Parameters": [
        {"ParameterKey": "MPS3BucketName", "ParameterValue": "lerian-cloudformation-templates"},
        {"ParameterKey": "MPS3BucketRegion", "ParameterValue": "sa-east-1"},
        {"ParameterKey": "MPS3KeyPrefix", "ParameterValue": "releases/latest/"},
        {"ParameterKey": "AvailabilityZone1", "ParameterValue": "sa-east-1a"},
        {"ParameterKey": "AvailabilityZone2", "ParameterValue": "sa-east-1b"},
        {"ParameterKey": "AvailabilityZone3", "ParameterValue": "sa-east-1c"},
        {"ParameterKey": "ControlPlaneURL", "ParameterValue": "https://api.lerian.studio"},
        {"ParameterKey": "EnrollmentToken", "ParameterValue": os.environ["ENROLLMENT_TOKEN"]},
        {"ParameterKey": "AgentChartVersion", "ParameterValue": "<agent-chart-version>"},
    ],
    "Capabilities": ["CAPABILITY_NAMED_IAM", "CAPABILITY_AUTO_EXPAND"],
}
with open(sys.argv[1], "w") as output:
    json.dump(request, output)
PY
unset ENROLLMENT_TOKEN

aws cloudformation create-stack \
  --cli-input-json "file://$REQUEST_FILE" \
  --region sa-east-1
rm -f "$REQUEST_FILE"
trap - EXIT
```

**Step 2 — Product Infrastructure** (databases, auto-imports from Foundation):

```bash
aws cloudformation create-stack \
  --stack-name midaz-infra \
  --template-url https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml \
  --parameters \
    ParameterKey=MPS3BucketName,ParameterValue=lerian-cloudformation-templates \
    ParameterKey=MPS3BucketRegion,ParameterValue=sa-east-1 \
    ParameterKey=MPS3KeyPrefix,ParameterValue=releases/latest/ \
    ParameterKey=FoundationStackName,ParameterValue=lerian-foundation \
    ParameterKey=RDSMasterUsername,ParameterValue=postgres \
    ParameterKey=DocumentDBMasterUsername,ParameterValue=docdbadmin \
    ParameterKey=AmazonMQAdminUsername,ParameterValue=mqadmin \
  --capabilities CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
  --region sa-east-1
```

> VPC, subnets, EKS cluster, and OIDC are automatically imported from the Foundation stack via `Fn::ImportValue`. To override any value, use the `Existing*` parameters (e.g., `ExistingVpcId`, `ExistingClusterName`).

**Step 3 — Midaz.** Open the Lerian console, select this cluster's agent, and
create a Midaz release pointing at the `midaz-infra` stack. Ingress, replica
counts, and chart version are release settings in the console, not stack
parameters.

> **Tip:** You can deploy multiple product infrastructure stacks (e.g., Midaz + Tracer) on the same Foundation.

## Templates

| Template | Description |
|----------|-------------|
| `infrastructure.yaml` | Data services only — RDS, DocumentDB, ElastiCache, optional AmazonMQ (on by default), optional MSK (auto-imports from Foundation) |

## Key Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `ProjectName` | `midaz` | Resource naming prefix |
| `EnvironmentName` | `production` | Environment tag |
| `FoundationStackName` | `lerian-foundation` | Foundation stack to import VPC/EKS from |
| `RDSInstanceClass` | `db.t3.medium` | Database instance |
| `EnableAmazonMQ` | `true` | Creates the Amazon MQ (RabbitMQ) broker; with `false` no Amazon MQ resource or output exists and `AmazonMQAdminUsername` may be omitted |
| `EnableMSK` | `false` | Creates an Amazon MSK cluster (SASL/SCRAM over TLS, port 9096) for Midaz streaming |
| `MSKInstanceType` | `kafka.t3.small` | MSK broker instance type; ignored when `EnableMSK` is `false` |

### Amazon MQ (optional)

The default `EnableAmazonMQ=true` keeps the behavior of earlier template
versions: the stack creates the RabbitMQ broker and exports `AmazonMQEndpoint`,
`AmazonMQKMSKeyArn` and `AmazonMQSecretArn`. `AmazonMQAdminUsername` is
required in that mode: CreateStack rejects it empty. An existing stack updated
to this template version without the new parameter keeps its broker and exports.

Use `EnableAmazonMQ=false` for an environment where no service uses RabbitMQ,
for example Midaz's api and engine roles on the PostgreSQL engine
(`LEDGER_ENGINE=postgres`). With `false` no Amazon MQ resource, output or export
exists. `AmazonMQAdminUsername` may be omitted (a supplied value must still match
the format), and RDS, DocumentDB, ElastiCache and MSK are unaffected.

```bash
aws cloudformation create-stack \
  --stack-name midaz-infra \
  --template-url https://lerian-cloudformation-templates.s3.sa-east-1.amazonaws.com/releases/latest/products/midaz/infrastructure.yaml \
  --parameters \
    ParameterKey=MPS3BucketName,ParameterValue=lerian-cloudformation-templates \
    ParameterKey=MPS3BucketRegion,ParameterValue=sa-east-1 \
    ParameterKey=MPS3KeyPrefix,ParameterValue=releases/latest/ \
    ParameterKey=FoundationStackName,ParameterValue=lerian-foundation \
    ParameterKey=RDSMasterUsername,ParameterValue=postgres \
    ParameterKey=DocumentDBMasterUsername,ParameterValue=docdbadmin \
    ParameterKey=EnableAmazonMQ,ParameterValue=false \
  --capabilities CAPABILITY_NAMED_IAM CAPABILITY_AUTO_EXPAND \
  --region sa-east-1
```

> **Warning:** switching an existing stack to `EnableAmazonMQ=false` deletes the
> nested broker stack: the broker with every message in it, its secret, log group
> and KMS key (scheduled for deletion). Recreating it later starts empty. Before
> such an update, create and review a change set, confirm no service still uses
> the broker, and confirm no other stack imports the three exports (CloudFormation
> refuses to remove an export another stack imports;
> `aws cloudformation list-imports --export-name <stack-name>-AmazonMQEndpoint`
> shows importers).

### Amazon MSK (optional)

With `EnableMSK=true` the stack adds a nested MSK cluster with 3 brokers, one per
private subnet, so it needs exactly 3 private subnets: the Foundation stack
creates 3, and `ExistingPrivateSubnetIds` must also list 3. The stack then
outputs `MSKBootstrapBrokersSaslScram` and `MSKScramSecretArn` (the secret holds
the SCRAM `username` and `password`). Midaz authenticates with `SCRAM-SHA-512`
over TLS. Creating the cluster typically adds 20 to 40 minutes to the stack.

With the default `EnableMSK=false` no MSK resource is created and an existing
stack updated to this template version keeps the same resources.

Every parameter carries its own description in
[`infrastructure.yaml`](infrastructure.yaml); the CloudFormation console shows
them next to each field.

## Architecture

See [docs/ARCHITECTURE.md](../../docs/ARCHITECTURE.md) for full architecture details.

---

[Back to main README](../../README.md)
