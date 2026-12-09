"""Measure extraction on fixed synthetic cases. No database access or report registration."""
import argparse
import csv
import json
import os
from pathlib import Path
import sys
from time import perf_counter

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from gemini_key_store import read_saved_key
from resq_engine import extract_reports, make_incident, norm, resolve_cairo_location, risk_score

FIELDS = ("type", "location", "injured", "trapped", "deaths", "priority")


def area(value):
    if not value or value.startswith("غير محدد"):
        return None
    lat, lon, _ = resolve_cairo_location(value)
    return (lat, lon) if lat is not None else norm(value)


def truth(row):
    return {
        "type": row["type"], "priority": row["priority"], "location": area(row["location"]),
        **{field: int(row[field]) if row[field] else None for field in ("injured", "trapped", "deaths")},
    }


def run(rows, key="", mode="local"):
    timings, failures = [], []
    counters = dict.fromkeys(FIELDS, 0)
    errors = []
    tp = missed = false_alarm = model_cases = 0
    for index in range(0, len(rows), 4):
        batch = rows[index:index+4]
        cases = [make_incident(row["id"], row["report"]) for row in batch]
        started = perf_counter()
        used, error = extract_reports(cases, key)
        timings.append(round((perf_counter() - started) * 1000))
        if used:
            model_cases += len(batch)
        if error:
            failures.append({"cases": [row["id"] for row in batch], "message": error})
        for row, case in zip(batch, cases):
            expected = truth(row)
            _, priority, _ = risk_score(case)
            predicted = {
                "type": case["type"], "priority": priority, "location": area(case["location"]),
                **{field: None if case.get(f"{field}_unconfirmed") else case[field]
                   for field in ("injured", "trapped", "deaths")},
            }
            mismatches = {}
            for field in FIELDS:
                if expected[field] == predicted[field]:
                    counters[field] += 1
                else:
                    mismatches[field] = {"reference": expected[field], "predicted": predicted[field]}
            if mismatches:
                errors.append({"id": row["id"], "mismatches": mismatches})
            if expected["priority"] == "Critical":
                if priority == "Critical":
                    tp += 1
                else:
                    missed += 1
            elif priority == "Critical":
                false_alarm += 1
    return {
        "mode": mode, "cases": len(rows), "gemini_served_cases": model_cases,
        "failed_batches": failures, "correct_per_field": counters,
        "critical": {"detected": tp, "missed": missed, "false_alarms": false_alarm},
        "batch_latency_ms": timings, "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gemini", action="store_true", help="Run with the configured Gemini key, synthetic cases only.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with Path(__file__).with_name("intake_cases.tsv").open(encoding="utf-8") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    result = {"reference": "32 manually annotated synthetic Egyptian-Arabic reports", "local": run(rows)}
    if args.gemini:
        load_dotenv(ROOT / ".env")
        key = os.getenv("GOOGLE_API_KEY", "").strip()
        if not key and os.getenv("RESQ_ALLOW_KEY_SAVE") == "1":
            key = read_saved_key()
        if not key:
            parser.error("No configured Gemini key.")
        result["gemini"] = run(rows, key, "gemini_plus_local")
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps({name: {k: v for k, v in section.items() if k != "errors"}
                      for name, section in result.items() if isinstance(section, dict)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
