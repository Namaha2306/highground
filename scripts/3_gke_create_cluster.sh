#!/usr/bin/env bash
# Create the Google Cloud resources for HighGround. Run in Google Cloud Shell
# after choosing your project:   bash scripts/3_gke_create_cluster.sh
set -euo pipefail

REGION=australia-southeast1           # Sydney: closest Google region to Brisbane users
ZONE=australia-southeast1-a           # zonal cluster: one control plane, free under the GKE free tier
CLUSTER=highground
PROJECT_ID="$(gcloud config get-value project)"
echo "Using project: $PROJECT_ID"

# Turn on the APIs we need: Kubernetes Engine and Artifact Registry (image storage).
gcloud services enable container.googleapis.com artifactregistry.googleapis.com

# Create a private Docker image repository in the same region as the cluster.
gcloud artifacts repositories create highground \
  --repository-format=docker \
  --location="$REGION" \
  --description="HighGround container images" || echo "Repository already exists, continuing."

# Create a STANDARD (not Autopilot) GKE cluster:
#   --num-nodes 3          three VMs, so replicas can run on different machines (survive a node failure)
#   --machine-type         e2-medium = 2 shared vCPUs, 4 GB RAM per node
#   --disk-type/--disk-size  30 GB standard disks (the default 100 GB costs more and isn't needed)
#   --enable-autoscaling   let GKE add nodes (up to 5) if pods no longer fit, e.g. during a flood
gcloud container clusters create "$CLUSTER" \
  --zone "$ZONE" \
  --num-nodes 3 \
  --machine-type e2-medium \
  --disk-type pd-standard \
  --disk-size 30 \
  --enable-autoscaling --min-nodes 3 --max-nodes 5

# Save the cluster's credentials so kubectl talks to it.
gcloud container clusters get-credentials "$CLUSTER" --zone "$ZONE"

# Show the three nodes (all should be Ready).
kubectl get nodes
