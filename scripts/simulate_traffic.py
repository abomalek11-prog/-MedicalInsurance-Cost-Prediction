"""Send synthetic traffic to the API to demo monitoring and drift detection.

    python scripts/simulate_traffic.py --n 300                 # traffic like the training data
    python scripts/simulate_traffic.py --n 300 --drift         # older, heavier, more smokers

Then: python -m insurance_mlops.drift --current logs/predictions.jsonl
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

import httpx

REGIONS = ["northeast", "northwest", "southeast", "southwest"]


REFERENCE = Path(__file__).resolve().parents[1] / "reports" / "reference.csv"


def load_reference() -> list[dict]:
    with open(REFERENCE, newline="") as f:
        return [{**r, "age": int(r["age"]), "bmi": float(r["bmi"]), "children": int(r["children"])}
                for r in csv.DictReader(f)]


def sample(drift: bool, reference: list[dict]) -> dict:
    if not drift:  # resample real training rows -> same distribution, should NOT alert
        return random.choice(reference)
    # simulated population shift: older, higher BMI, many more smokers
    age, bmi, p_smoker = random.randint(45, 64), random.gauss(36, 4), 0.55
    return {
        "age": age,
        "sex": random.choice(["male", "female"]),
        "bmi": round(min(max(bmi, 16), 60), 1),
        "children": random.choices(range(6), weights=[43, 24, 18, 12, 2, 1])[0],
        "smoker": "yes" if random.random() < p_smoker else "no",
        "region": random.choice(REGIONS),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--drift", action="store_true")
    p.add_argument("--offline", metavar="JSONL", help="write samples to a prediction log instead of calling the API")
    args = p.parse_args()
    reference = load_reference()
    if args.offline:
        out = Path(args.offline)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "a") as f:
            for _ in range(args.n):
                f.write(json.dumps(sample(args.drift, reference)) + "\n")
        print(f"wrote {args.n} {'drifted' if args.drift else 'normal'} rows to {out}")
        return
    ok = 0
    with httpx.Client(base_url=args.url, timeout=10) as client:
        for _ in range(args.n):
            ok += client.post("/predict", json=sample(args.drift, reference)).status_code == 200
    print(f"sent {args.n} requests ({'drifted' if args.drift else 'normal'}), {ok} succeeded")


if __name__ == "__main__":
    main()
