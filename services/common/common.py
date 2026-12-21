"""Shared helpers for every HighGround microservice.

Each service is its own Flask app in its own container. They share only this
small helper module (copied into every image at build time):
  * one MongoDB connection per container (each service uses its own database)
  * JWT verification, so any service can check who is logged in without
    calling the auth service on every request
  * the pod name, returned on every response so the UI can show which
    replica served the request (this makes load balancing visible)
"""
import datetime as dt
import functools
import os
import socket

import jwt
from bson import ObjectId
from flask import Flask, g, jsonify, request
from pymongo import MongoClient
from pymongo.errors import PyMongoError

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-only-secret-change-me")
POD_NAME = os.environ.get("POD_NAME") or socket.gethostname()
SERVICE_VERSION = os.environ.get("SERVICE_VERSION", "v1")

_client = None


def get_db(name):
    """Return this service's own database (one MongoClient per process)."""
    global _client
    if _client is None:
        # serverSelectionTimeoutMS: if the primary fails, wait up to 10 s for the
        # replica set to elect a new one instead of failing the request at once.
        # retryWrites/retryReads: retry an operation once on the new primary.
        _client = MongoClient(MONGO_URL, serverSelectionTimeoutMS=10000, connectTimeoutMS=3000,
                              retryWrites=True, retryReads=True)
    return _client[name]


def now():
    return dt.datetime.now(dt.timezone.utc)


def to_json(doc):
    """Convert a MongoDB document into JSON-safe data."""
    out = {}
    for key, value in doc.items():
        if key == "_id":
            out["id"] = str(value)
        elif isinstance(value, ObjectId):
            out[key] = str(value)
        elif isinstance(value, dt.datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=dt.timezone.utc)
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


def parse_id(raw):
    try:
        return ObjectId(raw)
    except Exception:
        return None


def make_token(user):
    payload = {
        "sub": str(user["_id"]),
        "name": user["name"],
        "suburb": user.get("suburb", ""),
        "exp": now() + dt.timedelta(hours=12),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def require_auth(view):
    """Allow the request only with a valid 'Authorization: Bearer <token>'."""

    @functools.wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify(error="Please log in first."), 401
        try:
            claims = jwt.decode(header[7:], JWT_SECRET, algorithms=["HS256"])
        except jwt.ExpiredSignatureError:
            return jsonify(error="Your session has expired. Please log in again."), 401
        except jwt.InvalidTokenError:
            return jsonify(error="Invalid login token. Please log in again."), 401
        g.user = {"id": claims["sub"], "name": claims["name"], "suburb": claims.get("suburb", "")}
        return view(*args, **kwargs)

    return wrapper


def create_app(service_name, db_name, setup=None):
    """Build a Flask app with the health checks and headers every service needs.

    `setup` (indexes and demo data) runs once per container, on the first request
    after MongoDB is reachable, so containers can start in any order.
    """
    app = Flask(service_name)
    app.config["JSON_SORT_KEYS"] = False
    state = {"ready": setup is None}

    @app.before_request
    def run_setup_once():
        if not state["ready"] and request.path not in ("/livez",):
            try:
                setup()
                state["ready"] = True
            except Exception as exc:  # database not reachable yet
                return jsonify(error=f"Service is starting up, try again shortly ({exc.__class__.__name__})."), 503

    @app.after_request
    def add_served_by(response):
        # Shown in the UI: proves requests are spread across replicas.
        response.headers["X-Served-By"] = f"{service_name}/{POD_NAME}"
        response.headers["X-Service-Version"] = SERVICE_VERSION
        return response

    @app.get("/livez")
    def livez():
        # Liveness: the process is running. Kubernetes restarts the pod if this fails.
        return jsonify(status="alive", pod=POD_NAME)

    @app.get("/healthz")
    def healthz():
        # Readiness: a pod receives traffic once it has reached the database and run
        # its setup (the before_request hook returns 503 until then). After that it
        # stays ready during a brief database failover, so requests wait for the new
        # primary instead of every pod being taken out of the load balancer at once.
        return jsonify(status="ready", service=service_name, pod=POD_NAME, version=SERVICE_VERSION)

    @app.errorhandler(PyMongoError)
    def database_unavailable(exc):
        return jsonify(error="The database is switching over. Please try again in a few seconds."), 503

    @app.errorhandler(404)
    def not_found(_):
        return jsonify(error="Not found."), 404

    @app.errorhandler(405)
    def bad_method(_):
        return jsonify(error="Method not allowed."), 405

    return app


def body():
    """The request's JSON body, or an empty dict."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def clean_text(value, max_len):
    return str(value or "").strip()[:max_len]
