#!/usr/bin/env python3
"""Fail when a locally refreshed data file stops moving.

Four provinces (Zuid-Holland, Fryslan, Gelderland, Overijssel) cannot be collected from GitHub at all:
api.notubiz.nl drops connections from cloud runners and Notubiz makes no exceptions, see coverage.md
"Status van de bronnen" and outreach.md section 5. They are refreshed every Thursday from a home PC by
collector/refresh-notubiz.ps1, whose only report is a log file on that PC.

Twice that refresher has stopped without anyone noticing. Four skipped weeks in October 2026 (the repo
had uncommitted changes, so it exited early every time) and three empty weeks from 2026-11-20 (Notubiz
redesigned the vergadering page, so the parse matched nothing). Both times the data was three weeks old
before the weekly collector run crossed its 45-day ceiling and finally sent a failure mail.

This check runs daily and reduces that to a day. It only reads timestamps out of files already in the
repo, so the geo-IP block is irrelevant and the run takes seconds. It also covers the one case the
refresher cannot report on at all: the PC being switched off.
"""
import json
import os
import sys
from datetime import datetime, timezone

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

# Scopes that only ever get written from the home PC. The weekly GitHub collector keeps its own
# previous file for these (its guard), so their timestamps are a clean signal for the local refresher.
LOCAL_SCOPES = {
    "zuid-holland": "Zuid-Holland",
    "fryslan": "Fryslan",
    "gelderland": "Gelderland",
    "overijssel": "Overijssel",
}

# One weekly cycle (7 days) plus three days of slack. The scheduled task has StartWhenAvailable, so a
# run missed because the PC was off fires within a day of it waking; crossing 10 days therefore means
# two cycles were lost or collection itself is broken, not that the laptop was shut for an evening.
THRESHOLD_DAYS = 10


def age_days(path):
    with open(path, encoding="utf-8") as fh:
        stamp = json.load(fh)["meta"]["generated_at"]
    return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).total_seconds() / 86400, stamp


def alarm_today(age):
    """Alarm at THRESHOLD_DAYS, then once a week while it stays broken, instead of every single day.

    A daily mail for a month is how an alarm gets ignored, and during the October 2026 block there was
    nothing anyone could do about it anyway. Whole days are used deliberately: this runs at a fixed
    hour, so the age at each run advances by exactly one day and no day number is skipped. The workflow
    is scheduled ~12 hours away from the Thursday refresh for that reason, since with only an hour or
    two between them an hour of GitHub cron delay could step over a day number and defer the reminder
    by a week. The collector's own 45-day ceiling stays as the backstop if that ever happens.
    """
    return age >= THRESHOLD_DAYS and (int(age) - THRESHOLD_DAYS) % 7 == 0


def main():
    stale, broken, worst = [], [], 0.0
    for key, name in sorted(LOCAL_SCOPES.items()):
        path = os.path.join(DATA, key + ".json")
        try:
            age, stamp = age_days(path)
        except (OSError, ValueError, KeyError) as e:
            broken.append(f"{name}: {type(e).__name__} reading {key}.json ({e})")
            continue
        worst = max(worst, age)
        flag = "STALE" if age >= THRESHOLD_DAYS else "ok"
        print(f"  {name:<14} {stamp[:10]}  {age:5.1f} days  {flag}")
        if age >= THRESHOLD_DAYS:
            stale.append(f"{name} {age:.0f}d")

    for msg in broken:
        print(f"  {msg}")
    if broken:
        print("::error title=Data file unreadable::" + "; ".join(broken))
        return 1

    if not stale:
        print(f"\nAll local refreshes are current (oldest {worst:.1f} days, limit {THRESHOLD_DAYS}).")
        return 0

    print(f"\nStale: {', '.join(stale)}")
    if not alarm_today(worst):
        print("Already reported this week; staying quiet so the weekly mail does not become noise.")
        return 0

    print(
        "::error title=Notubiz refresh has stopped::"
        f"{', '.join(stale)} - the home PC refresh has not written these files for over "
        f"{THRESHOLD_DAYS} days. Check the log at %LOCALAPPDATA%\\wie-stemde-wat\\refresh-notubiz.log: "
        "a 'failed requests' line means the source is blocking, no such line means the portal markup "
        "changed and the parse needs fixing. See coverage.md, Status van de bronnen."
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
