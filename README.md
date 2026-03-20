# Dataiku Infrastructure Platform POC

A production-grade infrastructure proof-of-concept for operating the **Dataiku Data Science Studio** platform on AWS, built with Linux/UNIX engineering best practices, Terraform IaC, Ansible configuration management, Python operational tooling, and Grafana/Prometheus observability.

---

## Overview

This POC demonstrates the infrastructure engineering disciplines required to deploy, harden, and operate Dataiku at scale:

- **Linux/UNIX Operations** — kernel tuning, SSH hardening, firewall configuration, and automated security patching via Ansible
- **AWS Cloud Infrastructure** — VPC networking, EC2 Auto Scaling Groups, Application Load Balancer, RDS PostgreSQL, and IAM least-privilege roles, all provisioned with Terraform
- **Configuration Management** — Ansible `linux-baseline` role enforces a consistent, security-hardened OS baseline across all nodes
- **Operational Tooling** — Python health check script with disk, memory, TCP, DNS, and process checks; Nagios-compatible exit codes; JSON output for integration with monitoring pipelines
- **Observability** — Prometheus alerting rules and SLO recording rules for Dataiku instance availability, disk, memory, CPU, and network; Grafana dashboards for on-call visibility
- **Runbooks** — Operational runbooks integrated into the Ansible provisioning workflow for consistent incident response
- **CI/CD** — GitHub Actions pipeline with Terraform validation, Ansible YAML linting, Python test suite, health check dry-run, observability config validation, and automated deployment

---

## Architecture

```
                    ┌──────────────────────────────────────────┐
                    │             AWS (eu-west-2)               │
                    │                                          │
  Internet ─────► ALB (HTTPS 443) ──────────────────────────► │
                    │                                          │
                    │   ┌──────────────┐  ┌──────────────┐    │
                    │   │  App Server  │  │  App Server  │    │
                    │   │ (EC2 t3.med) │  │ (EC2 t3.med) │    │
                    │   │  :8080 App   │  │  :8080 App   │    │
                    │   │  :9100 PE    │  │  :9100 PE    │    │
                    │   └──────┬───────┘  └──────┬───────┘    │
                    │          │                  │            │
                    │   ┌──────▼──────────────────▼───────┐   │
                    │   │   RDS PostgreSQL 15 (encrypted)  │   │
                    │   └─────────────────────────────────┘   │
                    │                                          │
                    │   ┌──────────────────────────────────┐  │
                    │   │ Monitoring (Prometheus + Grafana) │  │
                    │   └──────────────────────────────────┘  │
                    └──────────────────────────────────────────┘
```

---

## Repository Structure

```
dataiku-infra-platform-poc/
├── terraform/
│   └── modules/
│       └── aws-compute/
│           └── main.tf              # VPC, subnets, SGs, ASG, ALB, IAM, RDS
├── ansible/
│   ├── site.yml                     # Top-level playbook
│   └── roles/
│       └── linux-baseline/
│           └── tasks/
│               └── main.yml         # Hardening, patching, monitoring, runbooks
├── scripts/
│   └── health_check.py             # Python operational health check script
├── observability/
│   └── prometheus-rules.yaml       # Prometheus alerting + SLO recording rules
├── .github/
│   └── workflows/
│       └── deploy.yml              # CI/CD: validate → test → deploy
└── tests/
    └── test_dataiku_infra.py       # pytest test suite (64 tests)
```

---

## Components

### Terraform — AWS Infrastructure (`terraform/modules/aws-compute/main.tf`)

Provisions the complete AWS environment:

| Resource | Details |
|----------|---------|
| **VPC** | 10.0.0.0/16, DNS support + hostnames enabled |
| **Subnets** | 3 private subnets across eu-west-2a/b/c |
| **Security Groups** | App servers (SSH from bastion only, 8080 from ALB, 9100 from monitoring), ALB (443 public), monitoring stack |
| **EC2 ASG** | Min 2 / max 8 / desired 3, Ubuntu 22.04, IMDSv2 required, ELB health checks |
| **ALB** | HTTPS termination, `/health` check, deletion protection enabled |
| **IAM Role** | Least-privilege: `s3:GetObject`+`s3:ListBucket` on configs bucket only, `secretsmanager:GetSecretValue`, `cloudwatch:PutMetricData` |
| **RDS** | PostgreSQL 15, storage encrypted (KMS), deletion protection, 7-day backups |

Security controls:
- **IMDSv2 required** on all EC2 instances (`http_tokens = "required"`) — prevents SSRF token theft
- Bastion host limits SSH ingress to corporate VPN CIDR (10.0.0.0/8)
- No public IP assignment on app servers

### Ansible — Linux Baseline Role (`ansible/roles/linux-baseline/tasks/main.yml`)

Enforces a security-hardened, monitoring-ready OS baseline:

| Task Group | Details |
|-----------|---------|
| **Patching** | `apt update` + `upgrade`, security-only packages, `unattended-upgrades` configured |
| **Kernel Tuning** | `sysctl`: `tcp_keepalive_time=300`, `somaxconn=65535`, `ip_local_port_range=1024 65535` |
| **SSH Hardening** | `PermitRootLogin no`, `PasswordAuthentication no` |
| **Firewall** | UFW default deny-incoming, allow SSH (22) + app port (8080) |
| **Monitoring** | `node_exporter` 1.8.0 installed as systemd service (`:9100`) |
| **Runbooks** | Operational runbooks symlinked for consistent incident response |

Tags: `baseline`, `patching`, `security`, `tuning`, `firewall`, `monitoring`, `runbooks`

### Health Check Script (`scripts/health_check.py`)

Python operational tooling for Dataiku node health monitoring:

```bash
# Human-readable output
python scripts/health_check.py

# JSON output for monitoring integrations
python scripts/health_check.py --json

# Custom thresholds
python scripts/health_check.py --threshold-disk 85 --threshold-mem 90
```

Checks:
- **Disk** — usage % per path, configurable warning/critical thresholds
- **Memory** — available vs total (via `/proc/meminfo` on Linux)
- **TCP connectivity** — `node_exporter` on `:9100`, configurable targets
- **DNS resolution** — `amazonaws.com`, `s3.amazonaws.com`
- **Process** — `node_exporter` running (via `pgrep`)

Exit codes follow the Nagios convention: 0=OK, 1=WARNING, 2=CRITICAL, 3=UNKNOWN.

### Observability (`observability/prometheus-rules.yaml`)

Prometheus `PrometheusRule` (Kubernetes Operator compatible) with 8 rules across 2 groups:

**`dataiku.linux` group:**
| Rule | Type | Threshold |
|------|------|-----------|
| `slo:dataiku_instance_availability:ratio_5m` | Recording | — |
| `DataikuInstanceDown` | Alert (critical) | `up == 0` for 2m |
| `DataikuHighDiskUsage` | Alert (warning) | >85% for 5m |
| `DataikuCriticalDiskUsage` | Alert (critical) | >95% for 2m |
| `DataikuHighMemoryUsage` | Alert (warning) | >90% for 5m |
| `DataikuHighCPULoad` | Alert (warning) | >85% for 10m |
| `DataikuSystemReboot` | Alert (info) | boot < 10min ago |

**`dataiku.network` group:**
| Rule | Type | Threshold |
|------|------|-----------|
| `DataikuHighNetworkErrors` | Alert (warning) | >10 errors/s for 5m |
| `DataikuNetworkSaturation` | Alert (warning) | >100MB/s transmit for 5m |

Grafana dashboards consume these metrics for on-call visibility and SLO tracking.

### CI/CD Pipeline (`.github/workflows/deploy.yml`)

| Job | Trigger | Actions |
|-----|---------|---------|
| `terraform-validate` | Push + PR | `terraform fmt -check`, `terraform init -backend=false`, `terraform validate` |
| `ansible-lint` | Push + PR | YAML syntax validation for all Ansible files |
| `tests` | Push + PR | `pytest tests/ -v` |
| `health-check-dry-run` | Push + PR | Dry-run health_check.py with high thresholds |
| `observability-check` | Push + PR | Validate Prometheus rules YAML, verify ≥8 rules |
| `deploy` | Push to main | AWS OIDC auth → Terraform apply → Ansible playbook |

---

## Getting Started

### Prerequisites

- Terraform >= 1.7.0
- Python 3.11+ with `pytest`, `pyyaml`
- Ansible 2.15+
- AWS credentials with appropriate permissions

### Run Tests

```bash
pip install pytest pyyaml
pytest tests/ -v
```

### Deploy Infrastructure

```bash
cd terraform/modules/aws-compute
terraform init
terraform plan -var="environment=staging"
terraform apply -var="environment=staging"
```

### Run Ansible Baseline

```bash
ansible-playbook ansible/site.yml \
  --inventory aws_ec2 \
  --tags "baseline,patching,security,monitoring" \
  --diff
```

### Health Check

```bash
python scripts/health_check.py --json
```

---

## Operational Runbooks

Runbooks are deployed to all nodes via the Ansible `linux-baseline` role (tagged `runbooks`). They cover:

- **Instance health degradation** — disk full, OOM, CPU saturation
- **Service restart procedures** — Dataiku DSS, node_exporter
- **Incident response** — escalation paths, post-incident review template
- **Patching runbook** — zero-downtime rolling update via ASG lifecycle hooks

The runbook symlink path is standardised across all nodes for consistent on-call response.

---

## Security Posture

| Control | Implementation |
|---------|---------------|
| IMDSv2 enforced | Launch template `http_tokens = "required"` |
| Least-privilege IAM | S3 + Secrets Manager + CloudWatch only |
| SSH hardened | No root login, no password auth |
| Network segmentation | App servers in private subnets; bastion only entry |
| Encrypted at rest | RDS KMS encryption, `storage_encrypted = true` |
| Automated patching | `unattended-upgrades` + Ansible `security` tag |
| Firewall | UFW default deny, allow-listed ports only |

---

## License

MIT
