#!/usr/bin/env bash
# Delete the Google Cloud resources so they stop costing money (run after marking).
# Run in Google Cloud Shell:   bash scripts/5_gke_cleanup.sh
set -euo pipefail
REGION=australia-southeast1
ZONE=australia-southeast1-a

# Delete the cluster: its 3 VMs, the load balancer and the MongoDB disk go with it.
gcloud container clusters delete highground --zone "$ZONE" --quiet

# Delete the stored container images.
gcloud artifacts repositories delete highground --location "$REGION" --quiet

# Check that nothing is left running.
gcloud compute instances list
gcloud compute disks list
