#!/usr/bin/env bash
set -euo pipefail

# KubePulse EC2 Bootstrap Script (Ubuntu 24.04 LTS, t3.small 2 vCPU / 2 GiB RAM)
# Installs Docker, lightweight k3s Kubernetes, configures kubeconfig for ubuntu,
# and deploys ultra-lightweight Prometheus + kube-state-metrics + Grafana.

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MONITORING_MANIFEST="${REPO_DIR}/monitoring/k8s-monitoring.yaml"

echo "[1/6] Updating apt packages and installing prerequisites..."
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl git python3 python3-venv

echo "[2/6] Configuring 2 GB swapfile (safe buffer for container builds)..."
if ! swapon --show | grep -q '/swapfile'; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

echo "[3/6] Installing Docker..."
if ! command -v docker >/dev/null 2>&1; then
  sudo apt-get install -y docker.io
  sudo systemctl enable --now docker
fi
sudo usermod -aG docker "$USER" || true

echo "[4/6] Installing lightweight k3s Kubernetes (single binary, low RAM)..."
if ! command -v k3s >/dev/null 2>&1; then
  # Disable Traefik & ServiceLB to save ~150 MiB RAM; apps expose directly via NodePort 30080
  curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="server --disable traefik --disable servicelb --write-kubeconfig-mode 644" sh -
fi

echo "[5/6] Configuring kubectl access for $USER..."
mkdir -p "$HOME/.kube"
sudo cp /etc/rancher/k3s/k3s.yaml "$HOME/.kube/config"
sudo chown "$USER:$USER" "$HOME/.kube/config"
chmod 600 "$HOME/.kube/config"

echo "[6/6] Waiting for k3s node and deploying lightweight Prometheus + Grafana..."
until kubectl get nodes 2>/dev/null | grep -q " Ready"; do
  sleep 2
done

kubectl apply -f "${MONITORING_MANIFEST}"
kubectl rollout status deployment/kube-state-metrics -n monitoring --timeout=180s
kubectl rollout status deployment/prometheus -n monitoring --timeout=180s
kubectl rollout status deployment/grafana -n monitoring --timeout=180s

echo ""
echo "=========================================================="
echo " KubePulse EC2 (k3s) environment is ready!"
echo "=========================================================="
echo "Next steps:"
echo "  1. Re-login (or run: newgrp docker) so docker group takes effect."
echo "  2. Deploy an app publicly on NodePort 30080:"
echo "     python3 main.py deploy samples/hello-node --service-type NodePort --node-port 30080"
echo "  3. Access Grafana securely from your laptop via SSH tunnel:"
echo "     ssh -i ~/.ssh/kubepulse-key.pem -L 3000:127.0.0.1:3000 ubuntu@<EC2_PUBLIC_IP> 'kubectl port-forward svc/kube-prometheus-stack-grafana 3000:80 -n monitoring'"
