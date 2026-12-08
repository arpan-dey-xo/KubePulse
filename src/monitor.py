import json
import os
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

PROMETHEUS_URL = os.environ.get("KUBEPULSE_PROMETHEUS_URL", "http://127.0.0.1:9091")
PROMETHEUS_NAMESPACE = os.environ.get("KUBEPULSE_PROMETHEUS_NAMESPACE", "monitoring")
PROMETHEUS_SERVICE = os.environ.get(
    "KUBEPULSE_PROMETHEUS_SERVICE", "kube-prometheus-stack-prometheus"
)

_port_forward_process = None


def query_prometheus(query):
    """Execute an instant PromQL query against the Prometheus HTTP API."""
    params = urllib.parse.urlencode({"query": query})
    url = f"{PROMETHEUS_URL}/api/v1/query?{params}"

    with urllib.request.urlopen(url, timeout=10) as response:
        data = json.loads(response.read().decode("utf-8"))

    if data.get("status") != "success":
        raise RuntimeError(f"Prometheus query failed: {data}")

    return data["data"]["result"]


def is_prometheus_available():
    try:
        query_prometheus("up")
        return True
    except Exception:
        return False


def start_prometheus_port_forward():
    """Ensure Prometheus is reachable locally, starting kubectl port-forward if needed."""
    global _port_forward_process

    if is_prometheus_available():
        print("[KubePulse] Prometheus is already accessible.")
        return

    print("[KubePulse] Starting Prometheus port-forward...")

    _port_forward_process = subprocess.Popen(
        [
            "kubectl",
            "port-forward",
            f"svc/{PROMETHEUS_SERVICE}",
            "9091:9090",
            "-n",
            PROMETHEUS_NAMESPACE,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )

    for _ in range(20):
        if _port_forward_process.poll() is not None:
            stderr_output = ""
            if _port_forward_process.stderr:
                stderr_output = _port_forward_process.stderr.read().strip()
            _port_forward_process = None
            detail = f" ({stderr_output})" if stderr_output else ""
            raise RuntimeError(f"Prometheus port-forward exited{detail}")

        if is_prometheus_available():
            print("[KubePulse] Prometheus connection established.")
            return
        time.sleep(1)

    stop_prometheus_port_forward()
    raise RuntimeError(
        f"Could not connect to Prometheus svc/{PROMETHEUS_SERVICE} in namespace '{PROMETHEUS_NAMESPACE}'."
    )


def stop_prometheus_port_forward():
    global _port_forward_process

    if _port_forward_process and _port_forward_process.poll() is None:
        _port_forward_process.terminate()
        try:
            _port_forward_process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            _port_forward_process.kill()
        print("[KubePulse] Prometheus port-forward stopped.")

    if _port_forward_process and _port_forward_process.stderr:
        _port_forward_process.stderr.close()

    _port_forward_process = None


def get_deployment_health(deployment):
    query = (
        f'kube_deployment_status_replicas_available'
        f'{{deployment="{deployment}"}}'
    )

    result = query_prometheus(query)
    return int(float(result[0]["value"][1])) if result else 0


def get_pod_health(deployment):
    query = (
        f'kube_pod_status_phase'
        f'{{pod=~"{deployment}-.*",phase="Running"}}'
    )

    result = query_prometheus(query)
    return sum(int(float(item["value"][1])) for item in result)


def get_cpu_usage(deployment):
    for window in ("2m", "5m"):
        query = (
            f'sum(rate(container_cpu_usage_seconds_total'
            f'{{pod=~"{deployment}-.*",container!="",container!="POD"}}[{window}]))'
        )
        result = query_prometheus(query)
        if result:
            return round(float(result[0]["value"][1]), 5)
    return 0.0


def generate_health_report(deployment, expected_replicas=2, wait_seconds=25):
    """Collect deployment replica, pod, and CPU metrics from Prometheus."""
    start_prometheus_port_forward()

    try:
        deadline = time.time() + wait_seconds
        available_replicas = 0
        running_pods = 0
        cpu_usage = 0.0

        while True:
            available_replicas = get_deployment_health(deployment)
            running_pods = get_pod_health(deployment)
            cpu_usage = get_cpu_usage(deployment)

            if (
                available_replicas >= expected_replicas
                and running_pods >= expected_replicas
                and cpu_usage > 0.0
            ) or time.time() >= deadline:
                break

            time.sleep(3)

        return {
            "deployment": deployment,
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expected_replicas": expected_replicas,
            "available_replicas": available_replicas,
            "running_pods": running_pods,
            "cpu_cores_used": cpu_usage,
            "status": (
                "Healthy"
                if available_replicas >= expected_replicas and running_pods >= expected_replicas
                else "Needs Attention"
            ),
        }

    finally:
        stop_prometheus_port_forward()
