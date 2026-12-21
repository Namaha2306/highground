#!/usr/bin/env bash
# Deploy HighGround to the Kubernetes cluster built into Docker Desktop (your laptop).
# First enable it: Docker Desktop > Settings > Kubernetes > Enable Kubernetes.
# Run from the project root:   bash scripts/2_deploy_local.sh
set -euo pipefail
cd "$(dirname "$0")/.."

# Point kubectl at Docker Desktop's cluster (not a cloud cluster).
kubectl config use-context docker-desktop

# Create/update every object in k8s/base plus the local secret (-k = use kustomization.yaml).
kubectl apply -k k8s/local

# Make "highground" the default namespace, so later commands don't need -n highground.
kubectl config set-context --current --namespace=highground

# Wait for the 3 MongoDB members, then for the Job that joins them into a replica set.
kubectl rollout status statefulset/mongo --timeout=300s
kubectl wait --for=condition=complete job/mongo-init-replicaset --timeout=300s

# Wait until each deployment has all its pods ready (or fail after 5 minutes).
for d in auth hazards safety help frontend; do
  kubectl rollout status deployment/"$d" --timeout=300s
done

# Show every pod with its node and IP.
kubectl get pods -o wide
echo
echo "HighGround is running at http://localhost  (log in with demo@highground.app / flood2026)"
