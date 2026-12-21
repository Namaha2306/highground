"""Hazards service: residents report flood hazards and confirm each other's reports.

Owns the `highground_hazards` database (collection: hazards).
Features: list/filter hazards for the map, report a hazard, confirm a report,
mark a hazard as cleared, delete your own report, and per-suburb statistics.
"""
from bson import ObjectId
from flask import g, jsonify, request
from pymongo import DESCENDING

from common import body, clean_text, create_app, get_db, now, parse_id, require_auth, to_json
from suburbs import SUBURBS, valid_suburb

DB_NAME = "highground_hazards"
TYPES = {
    "flooded_road": "Flooded road",
    "power_outage": "Power outage",
    "landslip": "Landslip",
    "blocked_drain": "Blocked drain",
    "rising_water": "Rising water",
}

# Example reports so the map is not empty in a fresh deployment (marked as examples).
SEED = [
    ("seed-hz-1", "flooded_road", 3, "Rocklea", "Ipswich Rd underpass under about 1 m of water. Do not drive through.", "Example: Sam K."),
    ("seed-hz-2", "rising_water", 3, "Oxley", "Oxley Creek has broken its banks near the rail line.", "Example: Priya N."),
    ("seed-hz-3", "power_outage", 2, "Graceville", "Power out on Oxley Rd since 6 am.", "Example: Tom W."),
    ("seed-hz-4", "flooded_road", 2, "Milton", "Milton Rd near the Park Rd intersection is closed.", "Example: Ana L."),
    ("seed-hz-5", "landslip", 2, "Indooroopilly", "Small landslip on a hillside footpath, path blocked.", "Example: Jordan P."),
    ("seed-hz-6", "blocked_drain", 1, "West End", "Storm drain on Montague Rd blocked with debris.", "Example: Mei C."),
]


def hazards():
    return get_db(DB_NAME)["hazards"]


def setup():
    hazards().create_index([("created_at", DESCENDING)])
    hazards().create_index([("suburb", 1), ("status", 1)])
    for hid, kind, severity, suburb, text, who in SEED:
        lat, lng = SUBURBS[suburb]
        hazards().update_one(
            {"_id": hid},
            {"$setOnInsert": {
                "type": kind, "severity": severity, "suburb": suburb, "description": text,
                "lat": lat, "lng": lng, "status": "active", "reporter_id": "seed",
                "reporter_name": who, "confirmations": [], "created_at": now(), "example": True,
            }},
            upsert=True,
        )


app = create_app("hazards", DB_NAME, setup)


def find(raw_id):
    """Look a hazard up by id (example reports use string ids, user reports ObjectIds)."""
    oid = parse_id(raw_id)
    return hazards().find_one({"_id": oid if oid else raw_id})


def present(doc):
    data = to_json(doc)
    data["type_label"] = TYPES.get(doc.get("type"), doc.get("type"))
    data["confirm_count"] = len(doc.get("confirmations", []))
    data.pop("confirmations", None)
    return data


@app.get("/api/hazards")
def list_hazards():
    """Filters: ?suburb=Rocklea&type=flooded_road&status=active (default) or status=all."""
    query = {}
    status = request.args.get("status", "active")
    if status != "all":
        query["status"] = status
    if request.args.get("suburb"):
        query["suburb"] = request.args["suburb"]
    if request.args.get("type"):
        query["type"] = request.args["type"]
    docs = hazards().find(query).sort([("severity", DESCENDING), ("created_at", DESCENDING)]).limit(200)
    return jsonify(hazards=[present(d) for d in docs], types=TYPES)


@app.post("/api/hazards")
@require_auth
def create_hazard():
    data = body()
    kind = data.get("type")
    suburb = clean_text(data.get("suburb"), 40)
    description = clean_text(data.get("description"), 300)
    try:
        severity = int(data.get("severity", 2))
    except (TypeError, ValueError):
        severity = 0
    if kind not in TYPES:
        return jsonify(error="Choose a hazard type."), 400
    if severity not in (1, 2, 3):
        return jsonify(error="Severity must be 1 (low), 2 (medium) or 3 (high)."), 400
    if not valid_suburb(suburb):
        return jsonify(error="Choose a suburb from the list."), 400
    if len(description) < 5:
        return jsonify(error="Describe the hazard in a few words."), 400

    lat, lng = SUBURBS[suburb]
    try:  # optional exact pin from a map click
        if data.get("lat") is not None and data.get("lng") is not None:
            lat, lng = float(data["lat"]), float(data["lng"])
    except (TypeError, ValueError):
        pass

    doc = {
        "type": kind, "severity": severity, "suburb": suburb, "description": description,
        "lat": lat, "lng": lng, "status": "active",
        "reporter_id": g.user["id"], "reporter_name": g.user["name"],
        "confirmations": [], "created_at": now(), "example": False,
    }
    doc["_id"] = hazards().insert_one(doc).inserted_id
    return jsonify(hazard=present(doc)), 201


@app.post("/api/hazards/<hid>/confirm")
@require_auth
def confirm(hid):
    """Another resident confirms they can see the same hazard (once per person)."""
    doc = find(hid)
    if not doc:
        return jsonify(error="That report no longer exists."), 404
    if doc["reporter_id"] == g.user["id"]:
        return jsonify(error="You can't confirm your own report."), 400
    hazards().update_one({"_id": doc["_id"]}, {"$addToSet": {"confirmations": g.user["id"]}})
    return jsonify(hazard=present(find(hid)))


@app.post("/api/hazards/<hid>/clear")
@require_auth
def clear(hid):
    """Mark a hazard as cleared (water has gone down / power is back)."""
    doc = find(hid)
    if not doc:
        return jsonify(error="That report no longer exists."), 404
    hazards().update_one({"_id": doc["_id"]},
                         {"$set": {"status": "cleared", "cleared_by": g.user["name"], "cleared_at": now()}})
    return jsonify(hazard=present(find(hid)))


@app.delete("/api/hazards/<hid>")
@require_auth
def delete(hid):
    doc = find(hid)
    if not doc:
        return jsonify(error="That report no longer exists."), 404
    if doc["reporter_id"] != g.user["id"]:
        return jsonify(error="You can only delete your own reports."), 403
    hazards().delete_one({"_id": doc["_id"]})
    return jsonify(deleted=str(hid))


@app.get("/api/hazards/stats")
def stats():
    """Active hazards per suburb, most affected first (MongoDB aggregation)."""
    pipeline = [
        {"$match": {"status": "active"}},
        {"$group": {"_id": "$suburb", "count": {"$sum": 1}, "max_severity": {"$max": "$severity"}}},
        {"$sort": {"count": -1, "max_severity": -1}},
    ]
    rows = [{"suburb": r["_id"], "count": r["count"], "max_severity": r["max_severity"]}
            for r in hazards().aggregate(pipeline)]
    return jsonify(by_suburb=rows, active_total=sum(r["count"] for r in rows))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
