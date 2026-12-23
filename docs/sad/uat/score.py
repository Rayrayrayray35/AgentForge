"""Aggregate anonymous first-session records. No personal information is printed."""

import csv
import math
import statistics
import sys


def summarize(rows):
    seen = set()
    sus = []
    times = []
    on_time = 0
    successful = 0
    for row in rows:
        code = row["participant"].strip()
        if not code or code in seen:
            raise ValueError("Missing or repeated participant code")
        seen.add(code)
        seconds = float(row["seconds"])
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("seconds must be positive")
        if any(row[k] not in {"0", "1"} for k in ["deployed", "assisted"]):
            raise ValueError("deployed and assisted must be 0 or 1")
        if row["deployed"] == "1" and row["assisted"] == "0":
            times.append(seconds)
            successful += 1
            on_time += int(seconds <= 600)
        values = [int(row[f"q{i}"]) for i in range(1, 11)]
        if any(v not in range(1, 6) for v in values):
            raise ValueError("SUS responses must be integers from 1 to 5")
        sus.append(
            2.5 * sum(v - 1 if i % 2 == 0 else 5 - v for i, v in enumerate(values))
        )
    n = len(seen)
    if not n:
        return "No completed sessions. UAT pending."
    avg = statistics.mean(sus)
    outcome = (
        "insufficient sample"
        if n < 8
        else (
            "thresholds met"
            if on_time / n >= 0.8 and successful / n >= 0.9 and avg >= 80
            else "thresholds not met"
        )
    )
    median = statistics.median(times) if times else "N/A"
    return (
        f"n={n} U1={on_time}/{n} ({on_time / n:.1%}) U4={successful}/{n} "
        f"({successful / n:.1%}) U3={avg:.2f} median_seconds={median} | {outcome}"
    )


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8-sig", newline="") as source:
        print(summarize(csv.DictReader(source)))
