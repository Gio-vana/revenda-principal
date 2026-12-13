#!/usr/bin/env bash
# Prepara um servidor Ubuntu (ex.: AWS EC2 Ubuntu 24.04) para receber a plataforma.
# Rode uma única vez no servidor:  bash preparar-servidor.sh
# Instala o k3s (Kubernetes leve, de um nó só). O Traefik que vem com ele é desligado porque
# a entrada da plataforma é o Kong; o ServiceLB do k3s publica a porta 80 do Service do Kong.
set -euo pipefail

echo ">> Criando swap de 2 GB (instâncias pequenas têm pouca memória)"
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo "/swapfile none swap sw 0 0" | sudo tee -a /etc/fstab > /dev/null
fi

echo ">> Instalando o k3s"
curl -sfL https://get.k3s.io | INSTALL_K3S_EXEC="--disable traefik --write-kubeconfig-mode 644" sh -

echo ">> Esperando o nó ficar pronto"
until kubectl get nodes 2>/dev/null | grep -q " Ready"; do sleep 3; done
kubectl get nodes

echo ">> Pronto. O pipeline de deploy usa 'kubectl' e 'sudo k3s ctr images import' por SSH."
