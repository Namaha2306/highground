# One Dockerfile for all four Python microservices.
# Build each service from the services/ folder, choosing it with --build-arg:
#   docker build -f python.Dockerfile --build-arg SERVICE=auth -t highground-auth:v1 .
FROM python:3.12-slim

ARG SERVICE
WORKDIR /app

# Install dependencies first so this layer is cached between code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Shared helpers + this service's code only (each image contains one microservice).
COPY common/ ./
COPY ${SERVICE}/app.py ./app.py

ENV PYTHONUNBUFFERED=1
# Run as a non-root user.
RUN useradd --uid 10001 --no-create-home appuser
USER 10001

EXPOSE 5000
# gunicorn: production WSGI server, 2 worker processes x 4 threads per container.
# Threads keep the health checks answering even while other requests wait for the
# database (for example during startup or a MongoDB failover).
CMD ["gunicorn", "--workers", "2", "--threads", "4", "--worker-class", "gthread", "--bind", "0.0.0.0:5000", "--access-logfile", "-", "app:app"]
