import argparse
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from deployer import deploy_application, detect_runtime, get_app_name
from dockerfile_generator import generate_dockerfile
from monitor import (
    PROMETHEUS_NAMESPACE,
    PROMETHEUS_SERVICE,
    generate_health_report,
    start_prometheus_port_forward,
    stop_prometheus_port_forward,
)
from report import save_report
from repository import clone_repository, detect_stack


def check_environment(check_prometheus=False, runtime="auto"):
    """Verify required local/EC2 tools and cluster connectivity."""
    required_tools = ("git", "docker", "kubectl")
    for tool in required_tools:
        if shutil.which(tool) is None:
            raise RuntimeError(f"Required CLI tool not found in PATH: {tool}")

    active_runtime = detect_runtime(runtime)

    docker_check = subprocess.run(
        ["docker", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True
    )
    if docker_check.returncode != 0:
        raise RuntimeError(
            "Docker daemon is not running. Start Docker Desktop (local) or docker service (EC2) first."
        )

    kube_check = subprocess.run(
        ["kubectl", "cluster-info"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    if kube_check.returncode != 0:
        raise RuntimeError(
            "Kubernetes cluster is unreachable. Start k3s (EC2) or Minikube (local) and check KUBECONFIG."
        )

    print(
        f"[KubePulse] Pre-flight check passed: Docker and Kubernetes ({active_runtime}) are reachable."
    )

    if check_prometheus:
        start_prometheus_port_forward()
        stop_prometheus_port_forward()
        print(
            f"[KubePulse] Prometheus check passed: svc/{PROMETHEUS_SERVICE} in '{PROMETHEUS_NAMESPACE}'."
        )


def deploy(source, replicas=2, service_type="ClusterIP", node_port=None, runtime="auto"):
    """Run the full KubePulse workflow for a GitHub repo or local app path."""
    try:
        check_environment(runtime=runtime)

        # 1. Obtain application source
        if source.startswith("https://github.com/"):
            project_path = clone_repository(source)
        else:
            project_path = Path(source).resolve()

            if not project_path.is_dir():
                raise ValueError("Application directory does not exist.")

        # 2. Detect application technology
        stack = detect_stack(project_path)

        if stack not in ("Node.js", "Flask"):
            raise ValueError(f"Unsupported application: {stack}")

        print(f"[KubePulse] Detected technology: {stack}")

        # 3. Generate Dockerfile
        generate_dockerfile(project_path, stack)

        # 4. Build image and deploy to Kubernetes
        app_name = deploy_application(
            project_path,
            stack,
            replicas=replicas,
            service_type=service_type,
            node_port=node_port,
            runtime=runtime,
        )

        # 5. Wait for Kubernetes deployment
        print("[KubePulse] Waiting for deployment readiness...")

        subprocess.run(
            [
                "kubectl", "rollout", "status",
                f"deployment/{app_name}",
                "--timeout=120s",
            ],
            check=True,
        )

        # 6. Monitor application
        print("[KubePulse] Generating health report...")

        health_report = generate_health_report(app_name, expected_replicas=replicas)

        # 7. Save report
        save_report(health_report)

        print("[KubePulse] Workflow completed successfully.")

    except (
        ValueError,
        FileExistsError,
        subprocess.CalledProcessError,
        OSError,
        RuntimeError,
    ) as error:
        print(f"[KubePulse] Deployment failed: {error}")
        sys.exit(1)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="kubepulse",
        description="KubePulse: Automated Docker + Kubernetes deployment and monitoring CLI",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    deploy_parser = subparsers.add_parser(
        "deploy", help="Deploy a public GitHub repo or local directory"
    )
    deploy_parser.add_argument("source", help="GitHub HTTPS URL or local project path")
    deploy_parser.add_argument(
        "--replicas", type=int, default=2, help="Number of Pod replicas (default: 2)"
    )
    deploy_parser.add_argument(
        "--service-type",
        choices=("ClusterIP", "NodePort"),
        default="ClusterIP",
        help="Kubernetes Service type (default: ClusterIP; use NodePort for EC2 public access)",
    )
    deploy_parser.add_argument(
        "--node-port",
        type=int,
        default=None,
        help="Optional NodePort (30000-32767) when --service-type NodePort is used",
    )
    deploy_parser.add_argument(
        "--runtime",
        choices=("auto", "k3s", "minikube"),
        default="auto",
        help="Cluster runtime for loading images (default: auto)",
    )

    check_parser = subparsers.add_parser(
        "check", help="Verify Docker, Kubernetes (k3s/Minikube), and optionally Prometheus"
    )
    check_parser.add_argument(
        "--with-prometheus",
        action="store_true",
        help="Also verify Prometheus service connectivity",
    )
    check_parser.add_argument(
        "--runtime",
        choices=("auto", "k3s", "minikube"),
        default="auto",
        help="Expected cluster runtime (default: auto)",
    )

    status_parser = subparsers.add_parser(
        "status", help="Query Prometheus and save a JSON health report for an existing deployment"
    )
    status_parser.add_argument("app_name", help="Kubernetes deployment name")
    status_parser.add_argument(
        "--replicas", type=int, default=2, help="Expected Pod replicas (default: 2)"
    )
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    if args.command == "deploy":
        deploy(
            args.source,
            replicas=args.replicas,
            service_type=args.service_type,
            node_port=args.node_port,
            runtime=args.runtime,
        )
    elif args.command == "check":
        try:
            check_environment(check_prometheus=args.with_prometheus, runtime=args.runtime)
        except RuntimeError as error:
            print(f"[KubePulse] Check failed: {error}")
            sys.exit(1)
    elif args.command == "status":
        try:
            health_report = generate_health_report(
                args.app_name, expected_replicas=args.replicas
            )
            save_report(health_report)
            print(health_report)
        except (OSError, RuntimeError) as error:
            print(f"[KubePulse] Status check failed: {error}")
            sys.exit(1)
