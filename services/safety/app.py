"""Safety service: "I'm safe" / "I need help" check-ins.

Owns the `highground_safety` database (collection: checkins).
Each person has one current status; checking in again replaces it, so family and
neighbours always see the latest. Anyone can search the board by name or suburb.
"""
import re

from flask import g, jsonify, request
from pymongo import DESCENDING

from common import body, clean_text, create_app, get_db, now, require_auth, to_json

DB_NAME = "highground_safety"
STATUSES = {"safe": "I'm safe", "need_help": "I need help", "evacuated": "Evacuated"}

SEED = [
    ("seed-ck-1", "Example: Priya N.", "Oxley", "evacuated", "Staying with family in Kenmore."),
    ("seed-ck-2", "Example: Tom W.", "Graceville", "safe", "Upstairs and dry, no power."),
    ("seed-ck-3", "Example: Lena R.", "Rocklea", "need_help", "Water in the yard, elderly mum with me."),
]


def checkins():
    return get_db(DB_NAME)["checkins"]


def setup():
    checkins().create_index([("user_id", 1)], unique=True)
    checkins().create_index([("updated_at", DESCENDING)])
    for cid, name, suburb, status, note in SEED:
        checkins().update_one(
            {"user_id": cid},
            {"$setOnInsert": {"user_id": cid, "name": name, "suburb": suburb, "status": status,
                              "note": note, "updated_at": now(), "example": True}},
            upsert=True,
        )


app = create_app("safety", DB_NAME, setup)


@app.post("/api/checkins")
@require_auth
def check_in():
    data = body()
    status = data.get("status")
    if status not in STATUSES:
        return jsonify(error="Choose: I'm safe, I need help, or Evacuated."), 400
    doc = {
        "user_id": g.user["id"], "name": g.user["name"], "suburb": g.user["suburb"],
        "status": status, "note": clean_text(data.get("note"), 200),
        "updated_at": now(), "example": False,
    }
    # Upsert: one current status per person.
    checkins().update_one({"user_id": g.user["id"]}, {"$set": doc}, upsert=True)
    return jsonify(checkin=to_json(checkins().find_one({"user_id": g.user["id"]}))), 201


@app.get("/api/checkins")
def board():
    """Search with ?q=<name or suburb>; filter with ?status=need_help."""
    query = {}
    q = clean_text(request.args.get("q"), 40)
    if q:
        pattern = re.compile(re.escape(q), re.IGNORECASE)
        query["$or"] = [{"name": pattern}, {"suburb": pattern}]
    if request.args.get("status") in STATUSES:
        query["status"] = request.args["status"]
    docs = checkins().find(query).sort("updated_at", DESCENDING).limit(100)
    return jsonify(checkins=[to_json(d) for d in docs], statuses=STATUSES)


@app.get("/api/checkins/me")
@require_auth
def mine():
    doc = checkins().find_one({"user_id": g.user["id"]})
    return jsonify(checkin=to_json(doc) if doc else None)


@app.get("/api/checkins/summary")
def summary():
    counts = {key: 0 for key in STATUSES}
    for row in checkins().aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
        counts[row["_id"]] = row["n"]
    return jsonify(counts=counts, total=sum(counts.values()))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
