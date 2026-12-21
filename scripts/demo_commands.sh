#!/usr/bin/env bash
# Commands for the Week 13 demonstration, one block per marking criterion.
# Run them ONE AT A TIME (copy-paste), not as a whole script. Works on GKE and on
# Docker Desktop. Assumes the default namespace is "highground" (the deploy
# scripts set this).

# ---------------------------------------------------------------------------
# 0. Overview: microservices, each in its own containers
# ---------------------------------------------------------------------------
# Every Deployment (one per microservice) with desired/ready replica counts.
kubectl get deployments
# Every pod and the NODE it runs on: replicas are spread across the 3 nodes.
kubectl get pods -o wide
# Services: the internal ClusterIPs and the frontend's public EXTERNAL-IP.
kubectl get services

# ---------------------------------------------------------------------------
# 1. Scalability: change the number of containers while the app keeps running
# ---------------------------------------------------------------------------
# Manually scale the help service from 2 to 4 pods (--replicas = new pod count).
kubectl scale deployment/help --replicas=4
# Watch the new pods start (-l app=help shows only this service; Ctrl+C to stop).
kubectl get pods -l app=help -w
# Scale back down to 2.
kubectl scale deployment/help --replicas=2

# Automatic scaling: the HorizontalPodAutoscalers' current CPU vs target (60%).
kubectl get hpa
# Generate load on the hazards service from inside the cluster (runs until deleted):
#   busybox image, 'wget' in an endless loop against the hazards Service.
kubectl run load-generator --image=busybox:1.36 --restart=Never -- \
  /bin/sh -c "while true; do wget -q -O /dev/null http://hazards:5000/api/hazards; done"
# Watch the HPA add hazards pods as CPU rises (takes 1-2 minutes; Ctrl+C to stop).
kubectl get hpa hazards -w
# Stop the load; the HPA scales back down after a few minutes.
kubectl delete pod load-generator

# ---------------------------------------------------------------------------
# 2. Reliability: the app keeps working when containers or nodes fail
# ---------------------------------------------------------------------------
# Delete one hazards pod (simulates a crash). The other replica keeps serving,
# and the Deployment immediately creates a replacement pod.
kubectl delete pod "$(kubectl get pods -l app=hazards -o jsonpath='{.items[0].metadata.name}')"
kubectl get pods -l app=hazards
# Database failover: find the current PRIMARY member of the MongoDB replica set.
kubectl exec mongo-0 -- mongosh --quiet --eval 'rs.status().members.map(m => m.name + " " + m.stateStr).join("\n")'
# Delete the primary's pod (replace mongo-0 with the primary shown above). The two
# remaining members elect a new primary in ~10 s; keep using the app meanwhile.
kubectl delete pod mongo-0
# Show the new roles: another member is now PRIMARY, and mongo-0 rejoins as SECONDARY.
kubectl exec mongo-1 -- mongosh --quiet --eval 'rs.status().members.map(m => m.name + " " + m.stateStr).join("\n")'
# Optional, GKE only: simulate a whole node going down for maintenance.
# 'drain' evicts its pods (respecting the PodDisruptionBudgets) and they are
# rescheduled on the other nodes; 'uncordon' brings the node back.
#   NODE=$(kubectl get nodes -o jsonpath='{.items[0].metadata.name}')
#   kubectl drain "$NODE" --ignore-daemonsets --delete-emptydir-data
#   kubectl get pods -o wide
#   kubectl uncordon "$NODE"

# ---------------------------------------------------------------------------
# 3. Load balancing
# ---------------------------------------------------------------------------
# The footer of the web app shows which frontend pod and which backend pod
# answered each request. Refresh the page: the pod names change.
# From the terminal: 6 requests through the public load balancer, printing which
# frontend pod and which hazards pod served each one.
IP=$(kubectl get service frontend -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
for i in 1 2 3 4 5 6; do
  curl -s -o /dev/null -D - "http://${IP:-localhost}/api/hazards" | grep -i -E "x-frontend-pod|x-served-by"
done

# ---------------------------------------------------------------------------
# 4. Rolling update (v1 -> v2) and rollback (v2 -> v1)
# ---------------------------------------------------------------------------
# Current frontend image, e.g. .../highground-frontend:v1
IMAGE=$(kubectl get deployment frontend -o jsonpath='{.spec.template.spec.containers[0].image}')
# Roll out v2 (adds the emergency-numbers banner). Pods are replaced one at a
# time (maxSurge 1, maxUnavailable 0), so the site never goes down.
kubectl set image deployment/frontend frontend="${IMAGE%:*}:v2"
# Watch the rollout until every pod runs v2.
kubectl rollout status deployment/frontend
# Revision history of the deployment.
kubectl rollout history deployment/frontend
# Roll back to the previous version (v1); also a zero-downtime rolling update.
kubectl rollout undo deployment/frontend
kubectl rollout status deployment/frontend

# ---------------------------------------------------------------------------
# 5. Database: data persists on a persistent disk
# ---------------------------------------------------------------------------
# The three MongoDB volume claims (one 5 GB persistent disk per replica-set member).
kubectl get pvc
# Count documents in each microservice's own database (read from the replica set).
kubectl exec mongo-0 -- mongosh --quiet "mongodb://mongo-0.mongo,mongo-1.mongo,mongo-2.mongo/?replicaSet=rs0" --eval '
  for (const d of ["highground_auth","highground_hazards","highground_safety","highground_help"]) {
    const db2 = db.getSiblingDB(d);
    print(d, JSON.stringify(Object.fromEntries(db2.getCollectionNames().map(c => [c, db2[c].countDocuments()]))));
  }'
