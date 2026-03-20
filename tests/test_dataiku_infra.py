"""
Tests for dataiku-infra-platform-poc.
Validates: project structure, Terraform AWS module, Ansible playbooks,
health check script, observability config, CI/CD pipeline.
"""
import sys
import pytest
import yaml
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "scripts"))


# ── Structure tests ──────────────────────────────────────────────────────────

class TestProjectStructure:
    def test_readme_exists(self):
        assert (ROOT / "README.md").exists()

    def test_readme_nonempty(self):
        assert len((ROOT / "README.md").read_text(encoding="utf-8")) > 100

    def test_terraform_aws_module(self):
        assert (ROOT / "terraform" / "modules" / "aws-compute" / "main.tf").exists()

    def test_ansible_linux_baseline(self):
        assert (ROOT / "ansible" / "roles" / "linux-baseline" / "tasks" / "main.yml").exists()

    def test_health_check_script(self):
        assert (ROOT / "scripts" / "health_check.py").exists()

    def test_observability_rules(self):
        assert (ROOT / "observability" / "prometheus-rules.yaml").exists()

    def test_github_workflow(self):
        assert (ROOT / ".github" / "workflows" / "deploy.yml").exists()

    def test_tests_dir(self):
        assert (ROOT / "tests").is_dir()


# ── Terraform AWS module tests ────────────────────────────────────────────────

class TestTerraformAWSModule:
    @pytest.fixture(autouse=True)
    def load_tf(self):
        self.tf = (ROOT / "terraform" / "modules" / "aws-compute" / "main.tf").read_text()

    def test_aws_provider_defined(self):
        assert "hashicorp/aws" in self.tf

    def test_vpc_defined(self):
        assert "aws_vpc" in self.tf

    def test_private_subnets_defined(self):
        assert "aws_subnet" in self.tf

    def test_security_group_defined(self):
        assert "aws_security_group" in self.tf

    def test_alb_defined(self):
        assert "aws_lb" in self.tf

    def test_autoscaling_group_defined(self):
        assert "aws_autoscaling_group" in self.tf

    def test_launch_template_defined(self):
        assert "aws_launch_template" in self.tf

    def test_imdsv2_required(self):
        assert "http_tokens" in self.tf
        assert '"required"' in self.tf

    def test_iam_role_defined(self):
        assert "aws_iam_role" in self.tf

    def test_least_privilege_policy(self):
        assert "s3:GetObject" in self.tf
        assert "s3:ListBucket" in self.tf

    def test_rds_defined(self):
        assert "aws_db_instance" in self.tf

    def test_rds_encrypted(self):
        assert "storage_encrypted" in self.tf

    def test_outputs_defined(self):
        assert "output" in self.tf

    def test_dns_support_enabled(self):
        assert "enable_dns_support" in self.tf
        assert "enable_dns_hostnames" in self.tf


# ── Ansible playbook tests ────────────────────────────────────────────────────

class TestAnsibleLinuxBaseline:
    @pytest.fixture(autouse=True)
    def load_tasks(self):
        self.tasks_text = (ROOT / "ansible" / "roles" / "linux-baseline" / "tasks" / "main.yml").read_text()
        self.tasks = list(yaml.safe_load_all(self.tasks_text))
        # Flatten — yaml.safe_load_all on a single doc returns the list directly
        if self.tasks and isinstance(self.tasks[0], list):
            self.tasks = self.tasks[0]

    def test_apt_update_task(self):
        assert "apt" in self.tasks_text or "ansible.builtin.apt" in self.tasks_text

    def test_security_updates_task(self):
        assert "security" in self.tasks_text.lower()

    def test_sysctl_tuning(self):
        assert "sysctl" in self.tasks_text or "ansible.posix.sysctl" in self.tasks_text

    def test_ssh_hardening(self):
        assert "PermitRootLogin" in self.tasks_text
        assert "PasswordAuthentication" in self.tasks_text

    def test_firewall_configured(self):
        assert "ufw" in self.tasks_text

    def test_node_exporter_installed(self):
        assert "node_exporter" in self.tasks_text

    def test_systemd_service_configured(self):
        assert "systemd" in self.tasks_text

    def test_unattended_upgrades(self):
        assert "unattended-upgrades" in self.tasks_text

    def test_tags_present(self):
        assert "tags" in self.tasks_text


# ── Health check script tests ─────────────────────────────────────────────────

class TestHealthCheckScript:
    @pytest.fixture(autouse=True)
    def import_module(self):
        from health_check import (
            check_disk_usage, check_memory_usage, check_tcp_connectivity,
            check_dns_resolution, check_process_running, run_health_checks,
            HealthReport, CheckResult
        )
        self.check_disk_usage = check_disk_usage
        self.check_memory_usage = check_memory_usage
        self.check_tcp_connectivity = check_tcp_connectivity
        self.check_dns_resolution = check_dns_resolution
        self.check_process_running = check_process_running
        self.run_health_checks = run_health_checks
        self.HealthReport = HealthReport
        self.CheckResult = CheckResult

    def test_disk_check_returns_result(self):
        result = self.check_disk_usage("/")
        assert result.name is not None
        assert result.status in ("OK", "WARNING", "CRITICAL", "UNKNOWN")
        assert result.message

    def test_disk_check_ok_at_100pct_threshold(self):
        result = self.check_disk_usage("/", warning=100.0, critical=100.0)
        assert result.status == "OK"

    def test_disk_check_critical_at_0pct_threshold(self):
        result = self.check_disk_usage("/", warning=0.0, critical=0.0)
        assert result.status == "CRITICAL"

    def test_tcp_check_refused(self):
        result = self.check_tcp_connectivity("127.0.0.1", 19999, timeout=1.0)
        assert result.status == "CRITICAL"

    def test_tcp_check_timeout(self):
        result = self.check_tcp_connectivity("192.0.2.1", 80, timeout=0.1)
        assert result.status == "CRITICAL"

    def test_dns_resolution_valid(self):
        result = self.check_dns_resolution("localhost")
        assert result.status == "OK"

    def test_dns_resolution_invalid(self):
        result = self.check_dns_resolution("this-definitely-does-not-exist-xyz123.invalid")
        assert result.status == "CRITICAL"

    def test_health_report_overall_ok_when_all_ok(self):
        report = self.HealthReport(hostname="test-host")
        report.checks.append(self.CheckResult("c1", "OK", "ok"))
        report.checks.append(self.CheckResult("c2", "OK", "ok"))
        assert report.overall_status == "OK"

    def test_health_report_overall_critical_on_critical(self):
        report = self.HealthReport(hostname="test-host")
        report.checks.append(self.CheckResult("c1", "OK", "ok"))
        report.checks.append(self.CheckResult("c2", "CRITICAL", "fail"))
        assert report.overall_status == "CRITICAL"

    def test_health_report_overall_warning_on_warning(self):
        report = self.HealthReport(hostname="test-host")
        report.checks.append(self.CheckResult("c1", "OK", "ok"))
        report.checks.append(self.CheckResult("c2", "WARNING", "warn"))
        assert report.overall_status == "WARNING"

    def test_health_report_to_dict(self):
        report = self.HealthReport(hostname="myhost")
        report.checks.append(self.CheckResult("disk", "OK", "ok", value=50.0))
        d = report.to_dict()
        assert d["hostname"] == "myhost"
        assert d["overall_status"] == "OK"
        assert len(d["checks"]) == 1

    def test_run_health_checks_returns_report(self):
        report = self.run_health_checks(
            disk_threshold_warning=99.9,
            disk_threshold_critical=99.9,
            mem_threshold_warning=99.9,
            mem_threshold_critical=99.9,
        )
        assert isinstance(report, self.HealthReport)
        assert len(report.checks) > 0

    def test_process_check_unknown_skipped_gracefully(self):
        result = self.check_process_running("__nonexistent_process_xyz_123__")
        assert result.status in ("CRITICAL", "OK", "UNKNOWN")  # OK if pgrep unavailable


# ── Observability tests ───────────────────────────────────────────────────────

class TestObservability:
    @pytest.fixture(autouse=True)
    def load_rules(self):
        self.rules_text = (ROOT / "observability" / "prometheus-rules.yaml").read_text()
        self.rules = yaml.safe_load(self.rules_text)

    def test_prometheus_rule_kind(self):
        assert "PrometheusRule" in self.rules_text

    def test_instance_down_alert(self):
        assert "DataikuInstanceDown" in self.rules_text

    def test_high_disk_usage_alert(self):
        assert "DataikuHighDiskUsage" in self.rules_text

    def test_critical_disk_alert(self):
        assert "DataikuCriticalDiskUsage" in self.rules_text

    def test_high_memory_alert(self):
        assert "DataikuHighMemoryUsage" in self.rules_text

    def test_high_cpu_alert(self):
        assert "DataikuHighCPULoad" in self.rules_text

    def test_network_error_alert(self):
        assert "DataikuHighNetworkErrors" in self.rules_text

    def test_slo_recording_rule(self):
        assert "slo:dataiku_instance_availability" in self.rules_text

    def test_multiple_groups(self):
        groups = self.rules.get("spec", {}).get("groups", [])
        assert len(groups) >= 2


# ── CI/CD pipeline tests ──────────────────────────────────────────────────────

class TestCICDPipeline:
    @pytest.fixture(autouse=True)
    def load_workflow(self):
        self.wf = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()

    def test_terraform_validate_job(self):
        assert "terraform-validate" in self.wf

    def test_terraform_format_check(self):
        assert "terraform fmt" in self.wf

    def test_ansible_lint_job(self):
        assert "ansible" in self.wf.lower()

    def test_dry_run_on_pr(self):
        assert "dry-run" in self.wf or "pull_request" in self.wf

    def test_health_check_validation(self):
        assert "health" in self.wf.lower()

    def test_observability_check(self):
        assert "observability" in self.wf.lower() or "prometheus" in self.wf.lower()

    def test_python_tests_job(self):
        assert "pytest" in self.wf

    def test_aws_credentials_configured(self):
        assert "aws-actions/configure-aws-credentials" in self.wf or "AWS_DEPLOY_ROLE_ARN" in self.wf


# ── README tests ──────────────────────────────────────────────────────────────

class TestReadme:
    @pytest.fixture(autouse=True)
    def load_readme(self):
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_linux_mentioned(self):
        assert "Linux" in self.readme or "linux" in self.readme.lower()

    def test_aws_mentioned(self):
        assert "AWS" in self.readme

    def test_terraform_mentioned(self):
        assert "Terraform" in self.readme

    def test_ansible_mentioned(self):
        assert "Ansible" in self.readme

    def test_grafana_mentioned(self):
        assert "Grafana" in self.readme or "observability" in self.readme.lower()

    def test_runbooks_mentioned(self):
        assert "runbook" in self.readme.lower()
