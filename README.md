# KubePulse

KubePulse is a lightweight Python-based DevOps automation toolkit that accepts a public GitHub repository (or local app directory), detects whether it is a **Node.js** or **Python Flask** application, generates a `Dockerfile`, builds and loads the container image into **Kubernetes** (**Minikube** locally or **k3s** on AWS EC2), deploys multiple replicas, queries **Prometheus** for health and CPU metrics, and saves a timestamped JSON health report.

---

## Architecture

```mermaid
flowchart LR
    User["Developer / Presenter"] -->|CLI: python main.py deploy| CLI["KubePulse CLI (Python)"]
    CLI -->|1. Clone / Pull| Repo["GitHub Repo or samples/"]
    CLI -->|2. Detect Stack & Dockerfile| Docker["Docker Build"]
    Docker -->|3. Load Image into k3s / Minikube| K8s["Kubernetes (k3s on EC2 / Minikube locally)"]
    CLI -->|4. kubectl apply| K8s
    K8s --> Pods["App Pods (2 Replicas)"]
    K8s --> Prom["Prometheus + kube-state-metrics"]
    Prom --> Grafana["Grafana Dashboards (SSH Tunnel)"]
    CLI -->|5. PromQL Query| Prom
    CLI -->|6. Save JSON| Reports["reports/*.json"]
    PublicUser["Browser / Demo Audience"] -->|HTTP :30080 NodePort on EC2| K8s
```

---

## Project Structure

```text
KubePulse/
├── main.py                      # CLI entry point (deploy & check commands)
├── requirements.txt             # Standard-library only (Python 3.10+)
├── src/
│   ├── repository.py            # Clones/updates GitHub repos & detects Node.js or Flask
│   ├── dockerfile_generator.py  # Generates minimal Dockerfiles
│   ├── deployer.py              # Builds image, loads into Minikube, renders & applies YAML
│   ├── monitor.py               # Port-forwards and queries Prometheus API
│   └── report.py                # Writes timestamped JSON health reports
├── templates/
│   └── kubernetes.yaml.tpl      # Deployment (2 replicas + resource limits) & Service template
├── monitoring/
│   ├── k8s-monitoring.yaml      # Ultra-lightweight Prometheus, kube-state-metrics & Grafana
│   └── values-lightweight.yaml  # Optional Helm values for kube-prometheus-stack
├── ec2/
│   └── setup-ec2.sh             # Ubuntu EC2 bootstrap script (Docker + Minikube + monitoring)
├── tests/
│   └── test_kubepulse.py        # Unit tests (Python unittest)
├── samples/                     # Sample Node.js & Flask apps
└── reports/                     # Generated JSON health reports
```

---

## 1. Local Setup (Windows / Linux, 8 GB RAM friendly)

### Prerequisites
- Python `3.10+`
- Git
- Docker Desktop (running)
- `kubectl`, `minikube`, and `helm`

### Start Minikube & Lightweight Monitoring
```bash
# Start Minikube with conservative memory/CPU limits for 8 GB laptops
minikube start --driver=docker --cpus=2 --memory=2048mb

# Install lightweight Prometheus, kube-state-metrics, and Grafana (once)
kubectl apply -f monitoring/k8s-monitoring.yaml
kubectl rollout status deployment/prometheus -n monitoring --timeout=180s
kubectl rollout status deployment/grafana -n monitoring --timeout=180s
```

### Verify Environment & Run Unit Tests
```bash
python -m unittest discover -s tests -v
python main.py check --with-prometheus
```

### Deploy Locally
```bash
# Deploy bundled Node.js sample
python main.py deploy samples/hello-node

# Or deploy a public GitHub Flask repo
python main.py deploy https://github.com/arpan-dey-xo/flask-deployment-dummy

# Access the deployed app locally
kubectl port-forward svc/hello-node 8080:80
```
Open `http://127.0.0.1:8080`.

---

## 2. AWS EC2 Deployment (`ap-south-1`, `t3.small` + k3s)

### Why k3s on EC2 `t3.small`?
Minikube with `--driver=docker` runs a full nested Kubernetes control plane inside a container (~1.2+ GiB baseline), leaving too little headroom on a 2 GiB `t3.small` instance when running Prometheus and Grafana. **k3s** runs natively as a single lightweight Kubernetes binary (~450 MiB), uses `containerd` directly, and binds `NodePort 30080` straight to the EC2 host with zero nested VM overhead.

### Recommended Instance & Security Group
- **Region**: `ap-south-1` (Mumbai)
- **AMI**: Ubuntu Server 24.04 LTS (`amd64`, 25 GB `gp3` EBS)
- **Instance Type**: `t3.small` (2 vCPU, 2 GiB RAM, Free Tier eligible)
- **Security Group Inbound Rules**:
  - `TCP 22` (SSH): **Your IP only** (`<YOUR_IP>/32`)
  - `TCP 30080` (App NodePort): `0.0.0.0/0` (for public demo access to deployed app)
  - **Do NOT expose** Prometheus (`9090`/`9091`) or Grafana (`3000`) publicly. Access them through SSH tunnels.

### Bootstrap EC2
1. Copy or clone the repository onto the EC2 instance (never copy `.aws/credentials` or `.pem` keys into the repo).
2. Run the bootstrap script (sets up 2 GB swap, Docker, **k3s**, `kubectl` config, and lightweight Prometheus + Grafana):
   ```bash
   chmod +x ec2/setup-ec2.sh
   ./ec2/setup-ec2.sh
   newgrp docker
   ```
3. Verify the cluster and monitoring stack:
   ```bash
   python3 main.py check --with-prometheus
   ```
4. Deploy an application publicly on NodePort `30080`:
   ```bash
   python3 main.py deploy samples/hello-node --service-type NodePort --node-port 30080
   ```
   Access the live app at `http://<EC2_PUBLIC_IP>:30080`.

### Secure Access to Grafana & Prometheus (SSH Tunnel)
Run from your laptop:
```bash
# Grafana (login: admin / admin) -> http://127.0.0.1:3000
ssh -i /path/to/my-key.pem -L 3000:127.0.0.1:3000 ubuntu@<EC2_PUBLIC_IP> \
  "kubectl port-forward svc/kube-prometheus-stack-grafana 3000:80 -n monitoring"

# Prometheus UI -> http://127.0.0.1:9091
ssh -i /path/to/my-key.pem -L 9091:127.0.0.1:9090 ubuntu@<EC2_PUBLIC_IP> \
  "kubectl port-forward svc/kube-prometheus-stack-prometheus 9090:9090 -n monitoring"
```

---

## 3. College Project Presentation / Demo Workflow

1. **Check Cluster Health**:
   ```bash
   python3 main.py check --with-prometheus
   ```
2. **Automated Deploy**:
   Run KubePulse on a Node.js or Flask repo:
   ```bash
   python3 main.py deploy https://github.com/arpan-dey-xo/flask-deployment-dummy --service-type NodePort --node-port 30080
   ```
   Point out each stage in output: repo clone/pull → stack detection (`Flask`) → `Dockerfile` generation → Docker build → image load (`k3s ctr` / `minikube`) → `kubectl apply` → `rollout status` → Prometheus query → JSON report in `reports/`.
3. **Verify Public Endpoint**:
   Open `http://<EC2_PUBLIC_IP>:30080` in a browser.
4. **Demonstrate Kubernetes Self-Healing**:
   ```bash
   kubectl get pods
   kubectl delete pod <one-pod-name>
   kubectl get pods -w
   ```
   Show Kubernetes immediately spinning up a replacement Pod to maintain `2/2` replicas.
5. **Show Monitoring & Report**:
   - Open Grafana via SSH tunnel (`http://127.0.0.1:3000`) to show live Pod/CPU dashboards.
   - Open the generated file in `reports/` to show the automated JSON health report.
