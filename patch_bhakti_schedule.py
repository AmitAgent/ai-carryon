#!/usr/bin/env python3
"""
patch_bhakti_schedule.py  --  fix Bhakti channel skipping uploads for days.

Problem
-------
should_generate_now() only allowed an upload when the CURRENT UTC hour was
exactly one of the DB peak hours. A late GitHub cron (e.g. 15:47 UTC) or a
skipped hourly run misses the slot, and nothing else could trigger an upload,
so the channel could go 2-3 days without posting.

What this patch changes (scheduler_bhakti.py only)
--------------------------------------------------
1. Grace window  : a peak hour stays open for BHAKTI_GRACE_HOURS (default 2)
                   after it starts, so a late cron still catches its slot.
2. Slot dedupe   : each peak slot is used once (no double upload when the
                   cron runs twice inside the same slot).
3. Starvation    : if nothing was posted in the last BHAKTI_MAX_GAP_HOURS
                   (default 12), upload now regardless of peak hours.
4. mark_posted   : records last_upload_hour_bhakti (UTC ISO) itself, so the
                   gap / slot checks do not depend on another module.

Usage (from repo root):
    python patch_bhakti_schedule.py            # apply
    python patch_bhakti_schedule.py --dry-run  # show what would change

A backup is written to scheduler_bhakti.py.bak_schedule. Idempotent.
"""
import py_compile
import re
import shutil
import sys

TARGET = "scheduler_bhakti.py"
MARKER = "# --- schedule fix: grace window + starvation fallback ---"

NEW_CONSTANTS = '''
''' + MARKER + '''
# A peak hour stays "open" this many hours after it starts (late GitHub cron).
GRACE_HOURS = int(os.environ.get("BHAKTI_GRACE_HOURS", "2"))
# If nothing was posted for this many hours, upload regardless of peak hours.
MAX_GAP_HOURS = int(os.environ.get("BHAKTI_MAX_GAP_HOURS", "12"))
'''

NEW_MARK_POSTED = '''def mark_posted_today(topic):
    from agents.database import db
    try:
        db.mark_posted(topic, channel="bhakti")
    except Exception as e:
        log(f"DB mark_posted error: {e}")
    try:
        from datetime import datetime, timezone
        db.set_meta("last_upload_hour_bhakti", datetime.now(timezone.utc).isoformat())
    except Exception as e:
        log(f"DB last_upload meta error: {e}")


'''

NEW_SHOULD_GENERATE = '''def _last_upload_utc():
    """Datetime (UTC, aware) of the last Bhakti upload, or None if unknown."""
    try:
        from datetime import datetime, timezone
        from agents.database import db
        last = db.get_meta("last_upload_hour_bhakti")
        if not last:
            return None
        dt = datetime.fromisoformat(last)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _current_slot(now, hours, grace):
    """Most recent peak slot start (UTC datetime) that is still open at `now`
    (current hour is the peak hour, or up to `grace` hours after it)."""
    from datetime import timedelta
    best = None
    for h in hours:
        back = (now.hour - h) % 24
        if back <= grace:
            start = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=back)
            if best is None or start > best:
                best = start
    return best


def should_generate_now():
    from datetime import datetime, timezone
    from agents.database import db

    if get_posted_count_today() >= VIDEOS_PER_DAY:
        return False, "Daily quota reached"

    now = datetime.now(timezone.utc)
    last = _last_upload_utc()

    # Safety net: never let the channel go silent for days.
    try:
        recent = db.get_recent_posted(hours=MAX_GAP_HOURS, channel="bhakti")
        if not recent:
            return True, f"STARVATION FALLBACK: nothing posted in last {MAX_GAP_HOURS}h"
    except Exception as e:
        log(f"Starvation check skipped: {e}")

    if last is not None:
        gap = (now - last).total_seconds() / 3600
        if gap < 1.0:
            return False, f"Only {gap:.1f}h since last Bhakti upload - need 1h gap"

    adaptive_hours = get_adaptive_hours()
    slot = _current_slot(now, adaptive_hours, GRACE_HOURS)
    if slot is None:
        return False, (f"Current hour {now.hour:02d}:00 UTC not in best hours "
                       f"{adaptive_hours} (+{GRACE_HOURS}h grace)")

    if last is not None and last >= slot:
        return False, f"Slot {slot:%H}:00 UTC already used (last upload {last:%H:%M} UTC)"

    return True, (f"Current time {now:%H:%M} UTC is in slot {slot:%H}:00 "
                  f"of best hours {adaptive_hours} (+{GRACE_HOURS}h grace)")


'''


def main():
    dry = "--dry-run" in sys.argv
    src = open(TARGET, encoding="utf-8").read()

    if MARKER in src:
        print("Already patched - nothing to do.")
        return

    # 1. constants after the BHAKTI_MODE definition line
    m = re.search(r'^BHAKTI_MODE\s*=.*$', src, re.M)
    if not m:
        sys.exit("ERROR: could not find BHAKTI_MODE line")
    out = src[:m.end()] + "\n" + NEW_CONSTANTS + src[m.end():]

    # 2. mark_posted_today (up to get_adaptive_hours)
    pat_mark = re.compile(r'def mark_posted_today\(topic\):.*?(?=^def get_adaptive_hours)',
                          re.S | re.M)
    out, n1 = pat_mark.subn(lambda _m: NEW_MARK_POSTED, out, count=1)

    # 3. should_generate_now (up to generate_and_upload_bhakti)
    pat_gen = re.compile(r'def should_generate_now\(\):.*?(?=^def generate_and_upload_bhakti)',
                         re.S | re.M)
    out, n2 = pat_gen.subn(lambda _m: NEW_SHOULD_GENERATE, out, count=1)

    if n1 != 1 or n2 != 1:
        sys.exit(f"ERROR: expected 2 function replacements, got {n1} and {n2}. "
                 "File layout differs - nothing written.")

    if dry:
        print("Dry run OK: 3 edits would be applied to", TARGET)
        return

    shutil.copyfile(TARGET, TARGET + ".bak_schedule")
    open(TARGET, "w", encoding="utf-8").write(out)
    py_compile.compile(TARGET, doraise=True)
    print("Patched", TARGET, "(backup: scheduler_bhakti.py.bak_schedule)")
    print("Syntax check passed.")


if __name__ == "__main__":
    main()
