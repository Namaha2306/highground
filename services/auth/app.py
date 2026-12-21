"""Auth service: register, log in, and look up the current user.

Owns the `highground_auth` database (collection: users).
Logging out is done in the browser by discarding the token (JWTs are stateless,
so any replica of any service can verify a token without shared session state).
"""
import re

from flask import g, jsonify
from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError
from werkzeug.security import check_password_hash, generate_password_hash

from common import body, clean_text, create_app, get_db, make_token, now, require_auth
from suburbs import valid_suburb

DB_NAME = "highground_auth"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DEMO_USER = {
    "_id": "demo-user",
    "name": "Demo Resident",
    "email": "demo@highground.app",
    "suburb": "Rocklea",
}
DEMO_PASSWORD = "flood2026"


def users():
    return get_db(DB_NAME)["users"]


def setup():
    """Create the unique email index and the demo account (safe to run on every replica)."""
    users().create_index([("email", ASCENDING)], unique=True)
    users().update_one(
        {"_id": DEMO_USER["_id"]},
        {"$setOnInsert": {**DEMO_USER, "password": generate_password_hash(DEMO_PASSWORD), "created_at": now()}},
        upsert=True,
    )


app = create_app("auth", DB_NAME, setup)


def public(user):
    return {"id": str(user["_id"]), "name": user["name"], "email": user["email"], "suburb": user.get("suburb", "")}


@app.post("/api/auth/register")
def register():
    data = body()
    name = clean_text(data.get("name"), 60)
    email = clean_text(data.get("email"), 120).lower()
    password = str(data.get("password") or "")
    suburb = clean_text(data.get("suburb"), 40)

    if not name:
        return jsonify(error="Enter your name."), 400
    if not EMAIL_RE.match(email):
        return jsonify(error="Enter a valid email address."), 400
    if len(password) < 8:
        return jsonify(error="Use a password of at least 8 characters."), 400
    if not valid_suburb(suburb):
        return jsonify(error="Choose your suburb from the list."), 400

    user = {"name": name, "email": email, "suburb": suburb,
            "password": generate_password_hash(password), "created_at": now()}
    try:
        result = users().insert_one(user)
    except DuplicateKeyError:
        return jsonify(error="An account with this email already exists. Log in instead."), 409
    user["_id"] = result.inserted_id
    return jsonify(token=make_token(user), user=public(user)), 201


@app.post("/api/auth/login")
def login():
    data = body()
    email = clean_text(data.get("email"), 120).lower()
    user = users().find_one({"email": email})
    if not user or not check_password_hash(user["password"], str(data.get("password") or "")):
        return jsonify(error="Email or password is incorrect."), 401
    return jsonify(token=make_token(user), user=public(user))


@app.get("/api/auth/me")
@require_auth
def me():
    return jsonify(user=g.user)


@app.get("/api/auth/stats")
def stats():
    return jsonify(registered_users=users().count_documents({}))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
