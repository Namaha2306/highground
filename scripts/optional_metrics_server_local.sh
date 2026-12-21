#!/usr/bin/env bash
# OPTIONAL, laptop only. GKE already includes metrics-server; Docker Desktop does not,
# so without it the autoscalers (kubectl get hpa) show <unknown> CPU on a laptop.
# Run once:   bash scripts/optional_metrics_server_local.sh
set -euo pipefail

# Install metrics-server, the component that measures pod CPU and memory use.
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.7.2/components.yaml

# Docker Desktop's kubelet uses a self-signed certificate, so tell metrics-server
# to accept it (--kubelet-insecure-tls is for local testing only).
kubectl patch deployment metrics-server -n kube-system --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

# Wait until it is running, then show current pod CPU/memory use.
kubectl rollout status deployment/metrics-server -n kube-system --timeout=120s
sleep 30
kubectl top pods -n highground
