# KubePulse Prerequisites

KubePulse uses only the **Python standard library** (`requirements.txt` requires zero external `pip` packages), and relies on standard DevOps CLI tools depending on whether you run locally or on AWS EC2.

---

## 1. Local Machine Setup (Windows / Linux / macOS)

| Tool | Minimum / Tested | Purpose |
| :--- | :--- | :--- |
| **Python** | `3.10+` (tested on `3.14` / `3.12`) | Runs `main.py` and `src/*.py` |
| **Git** | `2.30+` | Clones and updates public GitHub repositories |
| **Docker Desktop / Engine** | Running daemon | Builds application container images |
| **kubectl** | `v1.28+` | Applies manifests, checks rollouts, port-forwards |
| **Minikube** | `v1.32+` | Local single-node Kubernetes cluster (`--driver=docker`) |

### Verify Local Tools
```bash
python --version
git --version
docker info
minikube version
kubectl version --client
```

### Start Local Cluster & Monitoring (8 GB RAM friendly)
```bash
minikube start --driver=docker --cpus=2 --memory=2048mb
kubectl apply -f monitoring/k8s-monitoring.yaml
python main.py check --with-prometheus
```

---

## 2. AWS EC2 Cloud Setup (`ap-south-1`, `t3.small`)

If deploying to AWS EC2 instead of your local laptop:

| Requirement | Details |
| :--- | :--- |
| **AWS Account + AWS CLI v2** | Configured via `aws configure` (keep `~/.aws/credentials` outside this repo) |
| **EC2 Instance** | `t3.small` (2 vCPU, 2 GiB RAM), Ubuntu Server 24.04 LTS, 25 GB `gp3` EBS |
| **EC2 Key Pair** | `.pem` private key stored outside repo (e.g., `~/.ssh/kubepulse-key.pem`) |
| **Security Group** | Inbound `TCP 22` from your IP (`<YOUR_IP>/32`) + `TCP 30080` (`0.0.0.0/0`) |

> On Ubuntu EC2, run `./ec2/setup-ec2.sh` once to automatically install **2 GB swap**, **Docker**, **k3s**, `kubectl` config, and the lightweight **Prometheus + Grafana** stack (`monitoring/k8s-monitoring.yaml`).

---

## 3. Target Application Requirements (Node.js / Flask)

Any public GitHub repository passed to `python main.py deploy <URL>` must satisfy:
- **Node.js**: Root `package.json` with a `"start"` script listening on port `3000`.
- **Python Flask**: `requirements.txt` (including `flask`) or a `.py` file importing `flask`, with an entrypoint (`app.py`, `main.py`, `server.py`, or `run.py`) listening on port `5000`.
