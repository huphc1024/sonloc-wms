"""Read and validate dispatcher-confirmed load plans without reserving orders."""
from collections import defaultdict

from sqlalchemy import text


PLAN_COLUMNS = """
    area, delivery_on, window_start, window_end, packages, weight_kg, volume_m3, version
"""


def serialize_plan(plan):
    return {
        "area": plan["area"],
        "delivery_on": plan["delivery_on"].isoformat(),
        "window_start": plan["window_start"].strftime("%H:%M"),
        "window_end": plan["window_end"].strftime("%H:%M"),
        "packages": plan["packages"],
        "weight_kg": float(plan["weight_kg"]),
        "volume_m3": float(plan["volume_m3"]),
        "version": plan["version"],
    }


def read_plans(db, ids):
    return db.execute(text(f"""
        SELECT so_id, area_key, {PLAN_COLUMNS} FROM delivery_order_load_plans WHERE so_id=ANY(:ids)
    """), {"ids": ids}).mappings().all()


def save_plan(db, so_id, data):
    params = {**data, "so_id": so_id, "area_key": data["area"].casefold()}
    if data["version"] == 0:
        query = f"""
            INSERT INTO delivery_order_load_plans (
                so_id, area, area_key, delivery_on, window_start, window_end, packages, weight_kg, volume_m3
            )
            VALUES (:so_id, :area, :area_key, :delivery_on, CAST(:window_start AS time),
                    CAST(:window_end AS time), :packages, :weight_kg, :volume_m3)
            ON CONFLICT (so_id) DO NOTHING
            RETURNING {PLAN_COLUMNS}
        """
    else:
        query = f"""
            UPDATE delivery_order_load_plans SET
                area=:area, area_key=:area_key, delivery_on=:delivery_on,
                window_start=CAST(:window_start AS time), window_end=CAST(:window_end AS time),
                packages=:packages, weight_kg=:weight_kg, volume_m3=:volume_m3, version=version+1
            WHERE so_id=:so_id AND version=:version RETURNING {PLAN_COLUMNS}
        """
    return db.execute(text(query), params).mappings().first()


def pick_suggestion(rows, capacity):
    by_area = defaultdict(list)
    for row in rows:
        by_area[row["area_key"]].append(row)

    best = []
    for group in by_area.values():
        # Try every anchor so no valid pair is lost to an unlucky first choice.
        for anchor in group:
            selection = [anchor]
            start, end = anchor["window_start"], anchor["window_end"]
            weight, volume = anchor["weight_kg"], anchor["volume_m3"]
            for candidate in group:
                if candidate["so_id"] == anchor["so_id"]:
                    continue
                next_start = max(start, candidate["window_start"])
                next_end = min(end, candidate["window_end"])
                next_weight = weight + candidate["weight_kg"]
                next_volume = volume + candidate["volume_m3"]
                if (next_start < next_end and next_weight <= capacity["max_weight_kg"]
                        and next_volume <= capacity["max_volume_m3"]):
                    start, end, weight, volume = next_start, next_end, next_weight, next_volume
                    selection.append(candidate)
            if len(selection) > max(1, len(best)):
                best = selection
    if not best:
        return None
    return {
        "area": best[0]["area"],
        "window_start": max(row["window_start"] for row in best).strftime("%H:%M"),
        "window_end": min(row["window_end"] for row in best).strftime("%H:%M"),
        "total_weight_kg": float(sum(row["weight_kg"] for row in best)),
        "total_volume_m3": float(sum(row["volume_m3"] for row in best)),
        "stops": [
            {"so_id": row["so_id"], "so_number": row["so_number"], "planned_packages": row["packages"],
             "weight_kg": float(row["weight_kg"]), "volume_m3": float(row["volume_m3"]), "version": row["version"]}
            for row in sorted(best, key=lambda entry: entry["so_id"])
        ],
    }


def matches_confirmation(db, stops, confirmation):
    quantities = {stop["so_id"]: stop["planned_packages"] for stop in stops}
    versions = confirmation["versions"]
    if len(quantities) != len(stops) or set(versions) != {str(so_id) for so_id in quantities}:
        return False
    plans = read_plans(db, list(quantities))
    return (
        len(plans) == len(stops)
        and all(plan["version"] == versions[str(plan["so_id"])]
                and plan["packages"] == quantities[plan["so_id"]]
                and plan["delivery_on"] == confirmation["delivery_on"] for plan in plans)
        and len({plan["area_key"] for plan in plans}) == 1
        and max(plan["window_start"] for plan in plans) < min(plan["window_end"] for plan in plans)
        and sum(plan["weight_kg"] for plan in plans) <= confirmation["max_weight_kg"]
        and sum(plan["volume_m3"] for plan in plans) <= confirmation["max_volume_m3"]
    )
