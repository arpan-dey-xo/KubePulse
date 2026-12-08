import os
import re
import shutil
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = PROJECT_ROOT / "templates" / "kubernetes.yaml.tpl"


def detect_runtime(runtime="auto"):
    """Select container runtime loader: 'k3s' or 'minikube'."""
    if runtime in ("k3s", "minikube"):
        return runtime
    if runtime != "auto":
        raise ValueError(f"Unsupported runtime: {runtime}")

    env_runtime = os.environ.get("KUBEPULSE_RUNTIME", "").lower()
    if env_runtime in ("k3s", "minikube"):
        return env_runtime

    if shutil.which("k3s") is not None:
        return "k3s"
    if shutil.which("minikube") is not None:
        return "minikube"
    raise RuntimeError("Neither k3s nor minikube was found in PATH.")


def load_image_into_cluster(image_name, runtime="auto"):
    """Load a locally built Docker image into k3s containerd or Minikube."""
    target = detect_runtime(runtime)

    if target == "k3s":
        print(f"[KubePulse] Importing {image_name} into k3s containerd...")
        k3s_cmd = ["k3s", "ctr", "images", "import", "-"]
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            k3s_cmd = ["sudo", *k3s_cmd]

        save_proc = subprocess.Popen(
            ["docker", "save", image_name],
            stdout=subprocess.PIPE,
        )
        import_proc = subprocess.run(
            k3s_cmd,
            stdin=save_proc.stdout,
            check=False,
        )
        if save_proc.stdout:
            save_proc.stdout.close()
        save_code = save_proc.wait()
        if save_code != 0 or import_proc.returncode != 0:
            raise RuntimeError(f"Failed to import {image_name} into k3s.")
    else:
        print(f"[KubePulse] Loading {image_name} into Minikube...")
        subprocess.run(["minikube", "image", "load", image_name], check=True)


def get_app_name(project_path):
    """Convert a project folder name into a valid Kubernetes DNS label (<= 63 chars)."""
    raw = Path(project_path).resolve().name.lower()
    sanitized = re.sub(r"[^a-z0-9-]", "-", raw).strip("-")
    sanitized = re.sub(r"-{2,}", "-", sanitized)[:63].strip("-")
    if not sanitized:
        raise ValueError(f"Could not derive a valid Kubernetes app name from: {project_path}")
    return sanitized


def render_kubernetes_manifest(
    app_name,
    image_name,
    container_port,
    replicas=2,
    service_type="ClusterIP",
    node_port=None,
):
    """Render Deployment + Service YAML from templates/kubernetes.yaml.tpl."""
    if service_type not in ("ClusterIP", "NodePort"):
        raise ValueError(f"Unsupported service type: {service_type}")

    if replicas < 1:
        raise ValueError("Replicas must be at least 1.")

    if node_port is not None:
        if service_type != "NodePort":
            raise ValueError("node_port can only be set when service_type is NodePort.")
        if not (30000 <= int(node_port) <= 32767):
            raise ValueError("node_port must be between 30000 and 32767.")

    node_port_block = f"\n      nodePort: {int(node_port)}" if node_port is not None else ""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")

    replacements = {
        "{{APP_NAME}}": app_name,
        "{{IMAGE_NAME}}": image_name,
        "{{CONTAINER_PORT}}": str(container_port),
        "{{REPLICAS}}": str(replicas),
        "{{SERVICE_TYPE}}": service_type,
        "{{NODE_PORT_BLOCK}}": node_port_block,
    }
    manifest = template
    for placeholder, value in replacements.items():
        manifest = manifest.replace(placeholder, value)
    return manifest


def deploy_application(
    project_path,
    stack,
    replicas=2,
    service_type="ClusterIP",
    node_port=None,
    runtime="auto",
):
    """Build Docker image, load into k3s/Minikube, and apply Kubernetes manifests."""
    project_path = Path(project_path).resolve()
    app_name = get_app_name(project_path)
    image_name = f"kubepulse/{app_name}:latest"

    if stack == "Node.js":
        container_port = 3000
    elif stack == "Flask":
        container_port = 5000
    else:
        raise ValueError(f"Unsupported stack: {stack}")

    def run(command):
        print(f"[KubePulse] Running: {' '.join(command)}")
        subprocess.run(command, check=True)

    run(["docker", "build", "-t", image_name, str(project_path)])
    load_image_into_cluster(image_name, runtime=runtime)

    manifest = render_kubernetes_manifest(
        app_name=app_name,
        image_name=image_name,
        container_port=container_port,
        replicas=replicas,
        service_type=service_type,
        node_port=node_port,
    )

    manifest_path = project_path / "kubernetes.yaml"
    manifest_path.write_text(manifest, encoding="utf-8")

    run(["kubectl", "apply", "-f", str(manifest_path)])

    print(f"[KubePulse] Deployment submitted: {app_name}")
    print(f"[KubePulse] Image: {image_name}")
    return app_name


if __name__ == "__main__":
    deploy_application("samples/hello-node", "Node.js")
