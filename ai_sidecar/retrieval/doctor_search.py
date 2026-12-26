"""Use vector scores for ranking only. Django supplies current profiles and slots."""

from . import vector_store

ALIASES = {
    "dermatology": "dermatologist skin specialist",
    "cardiology": "cardiologist heart specialist",
    "pediatrics": "pediatrician children's doctor",
    "orthopedics": "orthopedic bone and joint specialist",
    "ophthalmology": "ophthalmologist eye specialist",
}


def document(row):
    specialty = row["speciality"]
    aliases = ALIASES.get(specialty.casefold(), "")
    return f"{specialty} {aliases} {row['name']} {row['location']}"


def search(query, profiles, slots, speciality=None, location=None, dates=None):
    available = set()
    for slot in slots:
        schedule = slot["doctor_availability"]
        if dates is None or str(dates[0]) <= schedule["date"] <= str(dates[1]):
            available.add(schedule["doctor"])
    eligible = {
        str(row["id"]): row for row in profiles
        if row["is_available"] and row["id"] in available
        and (not speciality or row["speciality"].casefold() == speciality.casefold())
        and (not location or location.casefold() in row["location"].casefold())
    }
    if not eligible:
        return []
    ranked = vector_store.ranked("doctors", query)
    if speciality:
        # An explicit specialty can still be served by Django before the first reindex.
        scores = dict(ranked)
        return [eligible[k] for k in sorted(eligible, key=lambda k: -scores.get(k, -1))]
    candidates = [key for key, score in ranked if score >= 0.35 and key in eligible]
    if not candidates:
        return []
    indexed = vector_store.collection("doctors").get(ids=candidates, include=["metadatas"])
    snapshots = dict(zip(indexed["ids"], indexed["metadatas"]))
    return [
        eligible[key] for key in candidates
        if key in snapshots and all(
            snapshots[key][field] == eligible[key][field] for field in ("name", "speciality", "location")
        )
    ]
