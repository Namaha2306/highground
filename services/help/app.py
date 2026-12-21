"""Help service: residents post help requests and volunteers claim them.

Owns the `highground_help` database (collection: requests).
Lifecycle of a request:  open  ->  claimed (by a volunteer)  ->  done
"""
from flask import g, jsonify, request
from pymongo import DESCENDING, ReturnDocument

from common import body, clean_text, create_app, get_db, now, parse_id, require_auth, to_json
from suburbs import valid_suburb

DB_NAME = "highground_help"
KINDS = {
    "sandbags": "Sandbags",
    "evacuation": "Evacuation lift",
    "cleanup": "Clean-up crew",
    "supplies": "Food & supplies",
}

SEED = [
    ("seed-hp-1", "sandbags", "Rocklea", "Need 20 sandbags for a ground-floor unit before high tide tonight.", 2, "Example: Lena R."),
    ("seed-hp-2", "cleanup", "Fairfield", "Mud clean-up in the garage and yard. Gumboots supplied.", 4, "Example: Dev S."),
    ("seed-hp-3", "evacuation", "Oxley", "Two adults and a dog need a lift to the Chandler evacuation centre.", 3, "Example: Mark H."),
]


def requests_():
    return get_db(DB_NAME)["requests"]


def setup():
    requests_().create_index([("status", 1), ("created_at", DESCENDING)])
    for rid, kind, suburb, details, people, who in SEED:
        requests_().update_one(
            {"_id": rid},
            {"$setOnInsert": {"kind": kind, "suburb": suburb, "details": details, "people": people,
                              "status": "open", "requester_id": "seed", "requester_name": who,
                              "volunteer_id": None, "volunteer_name": None,
                              "created_at": now(), "example": True}},
            upsert=True,
        )


app = create_app("help", DB_NAME, setup)


def present(doc):
    data = to_json(doc)
    data["kind_label"] = KINDS.get(doc.get("kind"), doc.get("kind"))
    return data


def match_id(raw):
    oid = parse_id(raw)
    return oid if oid else raw


@app.get("/api/help")
def list_requests():
    """?status=open|claimed|done|all (default: open and claimed)."""
    status = request.args.get("status", "")
    if status in ("open", "claimed", "done"):
        query = {"status": status}
    elif status == "all":
        query = {}
    else:
        query = {"status": {"$in": ["open", "claimed"]}}
    if request.args.get("kind") in KINDS:
        query["kind"] = request.args["kind"]
    docs = requests_().find(query).sort("created_at", DESCENDING).limit(100)
    return jsonify(requests=[present(d) for d in docs], kinds=KINDS)


@app.post("/api/help")
@require_auth
def create_request():
    data = body()
    kind = data.get("kind")
    suburb = clean_text(data.get("suburb"), 40)
    details = clean_text(data.get("details"), 300)
    try:
        people = int(data.get("people", 1))
    except (TypeError, ValueError):
        people = 0
    if kind not in KINDS:
        return jsonify(error="Choose what kind of help you need."), 400
    if not valid_suburb(suburb):
        return jsonify(error="Choose a suburb from the list."), 400
    if len(details) < 5:
        return jsonify(error="Add a few details so volunteers know what to bring."), 400
    if not 1 <= people <= 50:
        return jsonify(error="Number of people must be between 1 and 50."), 400
    doc = {"kind": kind, "suburb": suburb, "details": details, "people": people, "status": "open",
           "requester_id": g.user["id"], "requester_name": g.user["name"],
           "volunteer_id": None, "volunteer_name": None, "created_at": now(), "example": False}
    doc["_id"] = requests_().insert_one(doc).inserted_id
    return jsonify(request=present(doc)), 201


@app.post("/api/help/<rid>/claim")
@require_auth
def claim(rid):
    """A volunteer takes an open request. Atomic, so two volunteers can't claim the same one."""
    doc = requests_().find_one({"_id": match_id(rid)})
    if not doc:
        return jsonify(error="That request no longer exists."), 404
    if doc["requester_id"] == g.user["id"]:
        return jsonify(error="You can't volunteer for your own request."), 400
    updated = requests_().find_one_and_update(
        {"_id": doc["_id"], "status": "open"},
        {"$set": {"status": "claimed", "volunteer_id": g.user["id"],
                  "volunteer_name": g.user["name"], "claimed_at": now()}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        return jsonify(error="Someone else has already volunteered for this one."), 409
    return jsonify(request=present(updated))


@app.post("/api/help/<rid>/complete")
@require_auth
def complete(rid):
    """The requester or the volunteer marks the job as done."""
    doc = requests_().find_one({"_id": match_id(rid)})
    if not doc:
        return jsonify(error="That request no longer exists."), 404
    if g.user["id"] not in (doc["requester_id"], doc.get("volunteer_id")):
        return jsonify(error="Only the requester or the volunteer can mark this as done."), 403
    if doc["status"] != "claimed":
        return jsonify(error="A volunteer needs to claim this request first."), 400
    updated = requests_().find_one_and_update(
        {"_id": doc["_id"]}, {"$set": {"status": "done", "done_at": now()}},
        return_document=ReturnDocument.AFTER,
    )
    return jsonify(request=present(updated))


@app.get("/api/help/summary")
def summary():
    counts = {"open": 0, "claimed": 0, "done": 0}
    for row in requests_().aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}]):
        counts[row["_id"]] = row["n"]
    return jsonify(counts=counts)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
