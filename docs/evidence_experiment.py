"""Local ingestion contract experiment, not an AWS/dbt/Power BI deployment."""
import csv
import hashlib
import io
import json

source = b"id,region,services\n1,North,12\n2,South,8\n3,North,-1\n2,South,8\n"
manifests = set()
accepted = {}
quarantined = []
def ingest(payload):
    digest = hashlib.sha256(payload).hexdigest()
    if digest in manifests:
        return "already_processed"
    for row in csv.DictReader(io.StringIO(payload.decode())):
        if int(row["services"]) < 0:
            quarantined.append(row["id"])
        elif row["id"] in accepted:
            quarantined.append(row["id"])
        else:
            accepted[row["id"]] = row
    manifests.add(digest)
    return "processed"
first, second = ingest(source), ingest(source)
total = sum(int(row["services"]) for row in accepted.values())
assert (first, second, len(accepted), len(quarantined), total) == ("processed", "already_processed", 2, 2, 20)
print(json.dumps({"raw_rows": 4, "accepted": len(accepted), "quarantined": len(quarantined), "service_total": total, "manifest_count": len(manifests), "rerun": second}, sort_keys=True))
