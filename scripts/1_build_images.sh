#!/usr/bin/env bash
# Build all HighGround container images (one image per microservice).
# Run from the project root:   bash scripts/1_build_images.sh
set -euo pipefail          # stop at the first error
cd "$(dirname "$0")/.."    # always run from the project root

# Four Python microservices share one Dockerfile; --build-arg SERVICE picks which
# service's code goes into the image. -t gives the image its name and version tag.
for service in auth hazards safety help; do
  docker build -f services/python.Dockerfile \
    --build-arg SERVICE="$service" \
    -t "highground-$service:v1" services
done

# Frontend (nginx UI + API gateway), built twice for the rolling-update demo:
# v1 = current release, v2 = new release that adds an emergency-numbers banner.
docker build --build-arg APP_VERSION=v1 -t highground-frontend:v1 services/frontend
docker build --build-arg APP_VERSION=v2 -t highground-frontend:v2 services/frontend

# List the images we just built.
docker images "highground-*"
