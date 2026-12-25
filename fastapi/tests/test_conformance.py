"""The conformance harness itself: what counts as volatile, and that a baseline never ages out.

A timestamp the backend makes while it runs is replaced by a placeholder that keeps its format.
The decision is made against now for a candidate's response and against the moment of recording
for a baseline's, so a baseline recorded hours ago still compares equal to a fresh response.
"""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import conformance  # noqa: E402

AT = datetime.fromisoformat("2026-12-20T03:45:28+08:00")  # when the baseline below was recorded


def response(moment: datetime) -> dict:
    """A response made at `moment`: the clock-made values in the formats FastBee writes them."""
    utc = moment.astimezone(timezone.utc)
    return {
        "timestamp": moment.isoformat(timespec="milliseconds"),  # Spring's error body
        "utc": utc.isoformat(timespec="milliseconds"),
        "utcNaive": utc.strftime("%Y-%m-%d %H:%M:%S"),  # a login log written in UTC without a zone
        "localNaive": moment.strftime("%Y-%m-%d %H:%M:%S"),
        "createTime": "2024-03-08 10:00:00",  # data, not the clock
        "expires": int(moment.timestamp() * 1000),
        "id": 20241220034528,
    }


RECORDED = response(AT)


def test_clock_made_values_become_placeholders_that_keep_the_format():
    assert conformance.scrub(RECORDED, AT) == {
        "timestamp": "<ts>.f+08:00",
        "utc": "<ts>.f+00:00",
        "utcNaive": "<ts>",
        "localNaive": "<ts>",
        "createTime": "2024-03-08 10:00:00",
        "expires": "<epoch-ms>",
        "id": 20241220034528,
    }


def test_a_baseline_recorded_hours_ago_still_equals_a_fresh_response():
    # against another time it is plain data again, as it is against now: AT is long past
    other = datetime.fromisoformat("2020-01-01T00:00:00+08:00")
    assert conformance.scrub(RECORDED, other) == RECORDED
    assert conformance.scrub(RECORDED) == RECORDED
    fresh = response(datetime.now().astimezone())  # the candidate's answer, scrubbed against now
    assert conformance.first_diff(conformance.scrub(RECORDED, AT), conformance.scrub(fresh)) is None


def test_hashes_and_upload_names_made_by_the_run_become_placeholders():
    moment = AT.astimezone(timezone(timedelta(hours=8))).strftime("%Y%m%d%H%M%S")
    text = (
        f"/profile/avatar/2024/12/20/a_{moment}A017.png "
        "$2a$10$N9qo8uLOickgx2ZMRZoMyeIjZAgcfl7p92ldGxad68LJZdL17lhWy"
    )
    # the day in an upload's folder goes too: the two backends need not run on the same day
    assert conformance.normalize(text, AT) == "/profile/avatar/2024/<month>/<day>/a_<uploaded>.png <bcrypt>"
    # a name of another moment is plain data again, as it is against now: AT is long past
    old = "/profile/avatar/2020/01/01/a_20200101120000A001.png"
    assert conformance.normalize(old, AT) == "/profile/avatar/2020/<month>/<day>/a_20200101120000A001.png"
    assert conformance.normalize(text) == f"/profile/avatar/2024/<month>/<day>/a_{moment}A017.png <bcrypt>"


def test_rows_a_scheduler_appended_are_accepted_only_in_append_mode():
    # the job log export: both schedulers write a row at every firing, a request that crosses a
    # minute boundary carries rows the recording did not have — past the last recorded one only
    recorded = {"sheets": [{"name": "Sheet1", "rows": {"1": {"cells": {"1": "a"}}, "2": {"cells": {"1": "b"}}}}]}
    fired = {
        "sheets": [
            {
                "name": "Sheet1",
                "rows": {
                    "1": {"cells": {"1": "a"}},
                    "2": {"cells": {"1": "b"}},
                    "3": {"cells": {"1": "c"}},
                    "4": {"cells": {"1": "d"}},
                },
            }
        ]
    }
    assert conformance.first_diff(recorded, fired) is not None
    assert conformance.first_diff(recorded, fired, appended=True) is None
    changed = {"sheets": [{"name": "Sheet1", "rows": {"1": {"cells": {"1": "a"}}, "2": {"cells": {"1": "x"}}, "3": {}}}]}
    assert conformance.first_diff(recorded, changed, appended=True) is not None  # a recorded row differs
    missing = {"sheets": [{"name": "Sheet1", "rows": {"1": {"cells": {"1": "a"}}, "3": {"cells": {"1": "c"}}}}]}
    assert conformance.first_diff(recorded, missing, appended=True) is not None  # a recorded row is gone
    first = {"sheets": [{"name": "Sheet1", "rows": {"0": {"cells": {"1": "-"}}, "1": {"cells": {"1": "a"}}, "2": {"cells": {"1": "b"}}}}]}
    assert conformance.first_diff(recorded, first, appended=True) is not None  # not past the last one
    named = {"sheets": [{"name": "Sheet1", "rows": {"1": {"cells": {"1": "a"}}, "2": {"cells": {"1": "b"}}, "x": {}}}]}
    assert conformance.first_diff(recorded, named, appended=True) is not None  # not a numbered row
