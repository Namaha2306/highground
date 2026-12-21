# HighGround: Brisbane community flood response

INFS3208 Individual Project (Type I: highly scalable and available web application)
Author: Namaha Bollar

HighGround helps Brisbane residents during a flood: they report hazards on a live
map, tell family they are safe, and ask for (or volunteer) help. Flood apps sit
almost idle for most of the year and then receive huge traffic spikes during a
flood, so it runs as microservices on Kubernetes, scaling out when demand rises
and staying up when parts of it fail.

## Features

| # | Feature | Microservice |
|---|---------|--------------|
| 1 | Register, log in and log out (JWT tokens) | `auth` |
| 2 | Report a hazard (flooded road, power outage, landslip, ...) and pin it on the map | `hazards` |
| 3 | Live hazard map and list, filtered by suburb, type and status | `hazards` |
| 4 | Confirm someone else's report ("I can see this too"), mark it cleared, delete your own | `hazards` |
| 5 | "I'm safe / Evacuated / I need help" check-in, plus a searchable safety board | `safety` |
| 6 | Help board: ask for sandbags, an evacuation lift, clean-up or supplies | `help` |
| 7 | Volunteers claim a request (atomically, so only one person can claim it) and mark it done | `help` |
| 8 | Live situation counters (active hazards, people needing help, open requests) | all |

## Architecture

```
 Users (browser)
      │  http://EXTERNAL-IP
      ▼
 GCP network load balancer  (Service type LoadBalancer)
      │
      ▼
 frontend pods ×2–6  (nginx: web UI + API gateway)            HPA: scales on CPU
      │  /api/auth   /api/hazards   /api/checkins   /api/help
      ▼          ▼              ▼                ▼
   auth ×2    hazards ×2–6   safety ×2        help ×2          (ClusterIP Services load-balance
      │          │              │                │               across each service's pods)
      └──────────┴──────┬───────┴────────────────┘
                        ▼
          MongoDB replica set: StatefulSet ×3 (1 primary + 2 secondaries),
          each member on its own 5 GB persistent disk
          (one database per microservice: highground_auth, _hazards, _safety, _help)
```

* **Microservices:** 4 Python/Flask APIs and 1 nginx frontend, each its own image and Deployment.
* **Orchestration:** Kubernetes (Google Kubernetes Engine, Standard zonal cluster, 3 × e2-medium nodes).
* **Load balancing:** a GCP network load balancer in front of the frontend pods; a Kubernetes Service in front of each microservice. Every response carries the pod name (`X-Served-By`, `X-Frontend-Pod`), shown in the app's footer.
* **Scalability:** `kubectl scale` and HorizontalPodAutoscalers (frontend and hazards, 2–6 pods at 60% CPU); the GKE cluster autoscaler adds nodes (3–5).
* **Reliability:** 2+ replicas of every service spread across nodes (pod anti-affinity), readiness/liveness probes and PodDisruptionBudgets. MongoDB is a 3-member replica set: if the primary fails, a new one is elected in about 10 seconds and the services reconnect automatically.
* **Rolling update and rollback:** `maxSurge: 1, maxUnavailable: 0`; frontend v2 adds an emergency-numbers banner.

## Database design (MongoDB)

Each microservice owns its own database, so services can change their data without
affecting each other (database-per-service pattern). Users are referenced by id and
display name, copied at write time, so no service needs to query another's database.

| Database | Collection | Main fields | Indexes |
|----------|------------|-------------|---------|
| `highground_auth` | `users` | name, email, suburb, password (salted PBKDF2 hash), created_at | `email` (unique) |
| `highground_hazards` | `hazards` | type, severity 1–3, suburb, description, lat, lng, status (active/cleared), reporter_id, reporter_name, confirmations[] (user ids), created_at | `created_at`; `suburb + status` |
| `highground_safety` | `checkins` | user_id, name, suburb, status (safe/evacuated/need_help), note, updated_at | `user_id` (unique: one current status per person); `updated_at` |
| `highground_help` | `requests` | kind, suburb, details, people, status (open → claimed → done), requester_id/name, volunteer_id/name, created_at | `status + created_at` |

* Confirming a hazard uses `$addToSet`, so each person counts once.
* Claiming a help request uses one atomic `find_one_and_update` with the condition `status: "open"`, so two volunteers can never claim the same request.
* Per-suburb statistics use a MongoDB aggregation pipeline (`$match → $group → $sort`).

## Project layout

```
services/
  common/           shared helpers (DB connection, JWT check, pod name) + suburb list
  auth/ hazards/ safety/ help/   one Flask app.py per microservice
  python.Dockerfile one Dockerfile for the 4 Python services (--build-arg SERVICE=...)
  requirements.txt
  frontend/         nginx.conf (gateway), Dockerfile (v1/v2), html/ (index.html, app.js, style.css)
k8s/
  base/             Deployments, Services, MongoDB StatefulSet, HPA, PodDisruptionBudgets
  local/            overlay for Docker Desktop Kubernetes
  gke/              overlay template for Google Kubernetes Engine
scripts/            numbered, commented commands to build, deploy, demo and clean up
tests/              API tests for all microservices (pytest + in-memory MongoDB)
docker-compose.yml  quick local run without Kubernetes
```

## Run it

Every command in `scripts/` has a comment explaining what it does and what its
parameters mean.

### A. On a laptop (Docker Desktop)

1. Docker Desktop → Settings → Kubernetes → **Enable Kubernetes** → Apply & restart.
2. In a terminal (Ubuntu/WSL or PowerShell with bash), from this folder:
   ```bash
   bash scripts/1_build_images.sh     # build the 6 images
   bash scripts/2_deploy_local.sh     # deploy to Docker Desktop's Kubernetes
   ```
3. Open http://localhost and log in with **demo@highground.app / flood2026**.
   If port 80 is busy on your PC: `kubectl port-forward service/frontend 8080:80`, then open http://localhost:8080.

Autoscaling on a laptop needs metrics-server (Google Cloud already has it): `bash scripts/optional_metrics_server_local.sh`.

Quick check without Kubernetes: `docker compose up -d --build`, then open http://localhost:8080 (uses a single MongoDB instead of the replica set).

### B. On Google Cloud (GKE), in Cloud Shell

```bash
git clone <this project> highground && cd highground   # or upload the zip and unzip it
gcloud config set project YOUR_PROJECT_ID
bash scripts/3_gke_create_cluster.sh    # Artifact Registry repo + 3-node GKE cluster (~5-10 min)
bash scripts/4_gke_push_and_deploy.sh   # build, push and deploy; prints the public URL
```

### C. Demo commands (scaling, failure, load balancing, rollout and rollback)

See `scripts/demo_commands.sh`. Run the commands one block at a time.

### D. Clean up (stop paying)

```bash
bash scripts/5_gke_cleanup.sh
```

## Tests

```bash
pip install -r tests/requirements.txt
pytest -q tests          # 6 test groups: every API endpoint, its error cases, and database failover
```

## Demo data

Each service adds a few example records (marked "example" in the UI) so a fresh
deployment isn't empty. Demo login: demo@highground.app / flood2026. Suburb map
positions are approximate suburb centres.

## AI/MT usage declaration

- **AI/MT tool:** Claude (Anthropic)
- **Where the AI/MT tool was used:** all source code (`services/`), Kubernetes manifests (`k8s/`), scripts (`scripts/`), tests (`tests/`), this README, and drafting the project proposal.
- **Purpose of use:** turning my project idea into a working implementation, explaining the cloud technologies used, and drafting documentation that I then reviewed and edited.
- **Prompts used (in order):** "Read the individual project specification and marking criteria and help me build a unique Type I scalable web application"; "Build the microservices, Kubernetes deployment and commented commands, and test them"; "Draft the proposal within 1,000 words and two pages."
