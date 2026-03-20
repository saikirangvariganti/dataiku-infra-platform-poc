#!/usr/bin/env python3
"""
Operational Health Check Script — Dataiku Infrastructure Platform POC
Checks: disk usage, memory, CPU, TCP connectivity, DNS resolution, process health.
Usage: python health_check.py [--json] [--threshold-disk 80] [--threshold-mem 85]
"""

import sys
import json
import socket
import subprocess
import shutil
import argparse
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class CheckResult:
    name: str
    status: str  # "OK" | "WARNING" | "CRITICAL" | "UNKNOWN"
    message: str
    value: Optional[float] = None
    threshold: Optional[float] = None


@dataclass
class HealthReport:
    hostname: str
    checks: List[CheckResult] = field(default_factory=list)

    @property
    def overall_status(self) -> str:
        statuses = [c.status for c in self.checks]
        if "CRITICAL" in statuses:
            return "CRITICAL"
        if "WARNING" in statuses:
            return "WARNING"
        if "UNKNOWN" in statuses:
            return "UNKNOWN"
        return "OK"

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "overall_status": self.overall_status,
            "checks": [
                {
                    "name": c.name,
                    "status": c.status,
                    "message": c.message,
                    "value": c.value,
                    "threshold": c.threshold,
                }
                for c in self.checks
            ],
        }


def check_disk_usage(path: str = "/", warning: float = 80.0, critical: float = 90.0) -> CheckResult:
    """Check disk usage percentage for a given path."""
    try:
        usage = shutil.disk_usage(path)
        pct = (usage.used / usage.total) * 100
        status = "OK"
        if pct >= critical:
            status = "CRITICAL"
        elif pct >= warning:
            status = "WARNING"
        return CheckResult(
            name=f"disk_{path.replace('/', '_').strip('_') or 'root'}",
            status=status,
            message=f"Disk {path}: {pct:.1f}% used ({usage.used // (1024**3)}GB / {usage.total // (1024**3)}GB)",
            value=round(pct, 2),
            threshold=critical,
        )
    except Exception as e:
        return CheckResult(name="disk", status="UNKNOWN", message=str(e))


def check_memory_usage(warning: float = 80.0, critical: float = 90.0) -> CheckResult:
    """Check system memory usage via /proc/meminfo."""
    try:
        meminfo = {}
        with open("/proc/meminfo") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    meminfo[parts[0].rstrip(":")] = int(parts[1])
        total = meminfo.get("MemTotal", 0)
        available = meminfo.get("MemAvailable", 0)
        if total == 0:
            return CheckResult(name="memory", status="UNKNOWN", message="Cannot read /proc/meminfo")
        used_pct = ((total - available) / total) * 100
        status = "OK"
        if used_pct >= critical:
            status = "CRITICAL"
        elif used_pct >= warning:
            status = "WARNING"
        return CheckResult(
            name="memory",
            status=status,
            message=f"Memory: {used_pct:.1f}% used ({(total - available) // 1024}MB / {total // 1024}MB)",
            value=round(used_pct, 2),
            threshold=critical,
        )
    except FileNotFoundError:
        # Non-Linux (macOS/Windows) — skip
        return CheckResult(name="memory", status="OK", message="Memory check skipped (non-Linux)")
    except Exception as e:
        return CheckResult(name="memory", status="UNKNOWN", message=str(e))


def check_tcp_connectivity(host: str, port: int, timeout: float = 5.0) -> CheckResult:
    """Check TCP connectivity to host:port."""
    name = f"tcp_{host}_{port}"
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.close()
        return CheckResult(name=name, status="OK", message=f"TCP {host}:{port} — CONNECTED")
    except socket.timeout:
        return CheckResult(name=name, status="CRITICAL", message=f"TCP {host}:{port} — TIMEOUT after {timeout}s")
    except ConnectionRefusedError:
        return CheckResult(name=name, status="CRITICAL", message=f"TCP {host}:{port} — CONNECTION REFUSED")
    except Exception as e:
        return CheckResult(name=name, status="CRITICAL", message=f"TCP {host}:{port} — {e}")


def check_dns_resolution(hostname: str, expected_ips: Optional[List[str]] = None) -> CheckResult:
    """Check DNS resolution for a hostname."""
    name = f"dns_{hostname.replace('.', '_')}"
    try:
        resolved = socket.gethostbyname(hostname)
        if expected_ips and resolved not in expected_ips:
            return CheckResult(
                name=name,
                status="WARNING",
                message=f"DNS {hostname} resolved to {resolved} (expected: {expected_ips})",
            )
        return CheckResult(name=name, status="OK", message=f"DNS {hostname} → {resolved}")
    except socket.gaierror as e:
        return CheckResult(name=name, status="CRITICAL", message=f"DNS {hostname} — RESOLUTION FAILED: {e}")


def check_process_running(process_name: str) -> CheckResult:
    """Check if a process is running by name."""
    name = f"process_{process_name}"
    try:
        result = subprocess.run(
            ["pgrep", "-f", process_name],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            pids = result.stdout.strip().split("\n")
            return CheckResult(name=name, status="OK", message=f"Process '{process_name}' running (PIDs: {', '.join(pids)})")
        return CheckResult(name=name, status="CRITICAL", message=f"Process '{process_name}' NOT found")
    except FileNotFoundError:
        # pgrep not available (Windows/limited env) — skip
        return CheckResult(name=name, status="OK", message=f"Process check skipped (pgrep unavailable)")
    except subprocess.TimeoutExpired:
        return CheckResult(name=name, status="UNKNOWN", message=f"Process check timed out")
    except Exception as e:
        return CheckResult(name=name, status="UNKNOWN", message=str(e))


def run_health_checks(
    disk_threshold_warning: float = 80.0,
    disk_threshold_critical: float = 90.0,
    mem_threshold_warning: float = 80.0,
    mem_threshold_critical: float = 90.0,
    tcp_checks: Optional[List[tuple]] = None,
    dns_checks: Optional[List[str]] = None,
    process_checks: Optional[List[str]] = None,
) -> HealthReport:
    """Run all configured health checks and return a HealthReport."""
    hostname = socket.gethostname()
    report = HealthReport(hostname=hostname)

    # Disk checks
    report.checks.append(check_disk_usage("/", disk_threshold_warning, disk_threshold_critical))
    try:
        report.checks.append(check_disk_usage("/var", disk_threshold_warning, disk_threshold_critical))
    except Exception:
        pass

    # Memory
    report.checks.append(check_memory_usage(mem_threshold_warning, mem_threshold_critical))

    # TCP connectivity
    for host, port in (tcp_checks or []):
        report.checks.append(check_tcp_connectivity(host, port))

    # DNS resolution
    for hostname_to_check in (dns_checks or []):
        report.checks.append(check_dns_resolution(hostname_to_check))

    # Process checks
    for proc in (process_checks or []):
        report.checks.append(check_process_running(proc))

    return report


def main():
    parser = argparse.ArgumentParser(description="Infrastructure health check script")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--threshold-disk", type=float, default=80.0, help="Disk warning threshold (%%)")
    parser.add_argument("--threshold-mem", type=float, default=85.0, help="Memory warning threshold (%%)")
    args = parser.parse_args()

    report = run_health_checks(
        disk_threshold_warning=args.threshold_disk,
        mem_threshold_warning=args.threshold_mem,
        tcp_checks=[
            ("localhost", 9100),   # node_exporter
        ],
        dns_checks=["amazonaws.com", "s3.amazonaws.com"],
        process_checks=["node_exporter"],
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"Host: {report.hostname}")
        print(f"Overall: {report.overall_status}")
        print("-" * 60)
        for check in report.checks:
            symbol = {"OK": "✓", "WARNING": "⚠", "CRITICAL": "✗", "UNKNOWN": "?"}.get(check.status, "?")
            print(f"  {symbol} [{check.status:<8}] {check.name}: {check.message}")

    # Exit code follows Nagios convention
    exit_codes = {"OK": 0, "WARNING": 1, "CRITICAL": 2, "UNKNOWN": 3}
    sys.exit(exit_codes.get(report.overall_status, 3))


if __name__ == "__main__":
    main()
