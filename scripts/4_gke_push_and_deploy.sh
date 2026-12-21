#!/usr/bin/env bash
# Build the images, push them to Artifact Registry, and deploy to the GKE cluster.
# Run in Google Cloud Shell from the project root:   bash scripts/4_gke_push_and_deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

REGION=australia-southeast1
PROJECT_ID="$(gcloud config get-value project)"
REGISTRY="$REGION-docker.pkg.dev/$PROJECT_ID/highground"

# Let docker log in to Artifact Registry using your gcloud account.
gcloud auth configure-docker "$REGION-docker.pkg.dev" --quiet

# Build every image (same script as on the laptop).
bash scripts/1_build_images.sh

# Tag each local image with its registry address and upload (push) it.
for image in auth:v1 hazards:v1 safety:v1 help:v1 frontend:v1 frontend:v2; do
  docker tag "highground-$image" "$REGISTRY/highground-$image"
  docker push "$REGISTRY/highground-$image"
done

# Create a random signing key for login tokens (kept out of the code and git).
if [ ! -f k8s/gke/secret.env ]; then
  echo "JWT_SECRET=$(openssl rand -hex 32)" > k8s/gke/secret.env
fi

# Fill the registry address into the GKE kustomization.
sed "s#REGISTRY#$REGISTRY#g" k8s/gke/kustomization.template.yaml > k8s/gke/kustomization.yaml

# Deploy everything to the cluster and make "highground" the default namespace.
kubectl apply -k k8s/gke
kubectl config set-context --current --namespace=highground

# Wait for the 3 MongoDB members, then for the Job that joins them into a replica set.
kubectl rollout status statefulset/mongo --timeout=300s
kubectl wait --for=condition=complete job/mongo-init-replicaset --timeout=300s

# Wait for every deployment to be fully ready.
for d in auth hazards safety help frontend; do
  kubectl rollout status deployment/"$d" --timeout=300s
done

# Pods and the nodes they landed on (replicas should be spread across nodes).
kubectl get pods -o wide

# Wait for Google's load balancer to give the frontend a public IP.
echo "Waiting for the public IP (1-3 minutes)..."
until IP=$(kubectl get service frontend -o jsonpath='{.status.loadBalancer.ingress[0].ip}') && [ -n "$IP" ]; do
  sleep 10
done
echo
echo "HighGround is live at http://$IP  (log in with demo@highground.app / flood2026)"
