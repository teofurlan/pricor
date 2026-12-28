import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from google.api_core.exceptions import PreconditionFailed

from pricor.usage.adapters import gcs_usage_totals
from pricor.usage.adapters.file_usage_totals import FileUsageTotals
from pricor.usage.adapters.gcs_usage_totals import GcsUsageTotals
from pricor.usage.application.record_usage import RecordUsage


class FakeBlob:
    def __init__(self, bucket):
        self._bucket = bucket
        self.generation = bucket.generation

    def download_as_bytes(self, *, if_generation_match, timeout, retry):
        self._bucket.request(timeout, retry)
        if if_generation_match != self._bucket.generation:
            raise PreconditionFailed("changed")
        return self._bucket.data

    def upload_from_string(self, data, *, content_type, if_generation_match, timeout, retry):
        self._bucket.request(timeout, retry)
        self._bucket.before_upload()
        with self._bucket.lock:
            if if_generation_match != self._bucket.generation:
                raise PreconditionFailed("changed")
            self._bucket.data = data.encode()
            self._bucket.generation += 1


class FakeBucket:
    def __init__(self, latency=0.0):
        self.data = b""
        self.generation = 0
        self.before_upload = lambda: None
        self.lock = threading.Lock()
        self.latency = latency
        self.error = None

    def request(self, timeout, retry):
        # The library's own retries last up to two minutes, whatever the timeout says.
        assert retry is None
        assert 0 < timeout <= 5
        time.sleep(self.latency)
        if self.error is not None:
            raise self.error

    def bucket(self, name):
        return self

    def get_blob(self, name, *, timeout, retry):
        self.request(timeout, retry)
        return FakeBlob(self) if self.generation else None

    def blob(self, name):
        return FakeBlob(self)


def file_totals(tmp_path):
    return FileUsageTotals(tmp_path / "usage.json")


def gcs_totals(tmp_path):
    return GcsUsageTotals("bucket", client=FakeBucket())


@pytest.mark.parametrize("make", [file_totals, gcs_totals])
def test_totals_accumulate_per_day_and_event(make, tmp_path):
    totals = make(tmp_path)
    assert totals.read() == {}

    totals.add("2026-12-27", "visit")
    totals.add("2026-12-28", "visit")
    totals.add("2026-12-28", "visit")
    totals.add("2026-12-28", "approved")

    assert totals.read() == {
        "2026-12-27": {"visit": 1},
        "2026-12-28": {"visit": 2, "approved": 1},
    }


def test_file_totals_survive_a_restart(tmp_path):
    file_totals(tmp_path).add("2026-12-28", "visit")

    assert file_totals(tmp_path).read() == {"2026-12-28": {"visit": 1}}


def test_gcs_write_that_lost_the_race_is_retried_without_overwriting():
    bucket = FakeBucket()
    ours = GcsUsageTotals("bucket", client=bucket)
    theirs = GcsUsageTotals("bucket", client=bucket)

    def another_instance_writes_first():
        bucket.before_upload = lambda: None
        theirs.add("2026-12-28", "approved")

    bucket.before_upload = another_instance_writes_first
    ours.add("2026-12-28", "visit")

    assert ours.read() == {"2026-12-28": {"approved": 1, "visit": 1}}


def test_simultaneous_events_from_two_instances_are_all_counted():
    bucket = FakeBucket(latency=0.01)
    instances = [GcsUsageTotals("bucket", client=bucket) for _ in range(2)]

    with ThreadPoolExecutor(max_workers=60) as pool:
        list(pool.map(lambda n: instances[n % 2].add("2026-12-28", "visit"), range(60)))

    assert instances[0].read() == {"2026-12-28": {"visit": 60}}


def test_events_that_could_not_be_saved_go_with_the_next_one():
    bucket = FakeBucket()
    totals = GcsUsageTotals("bucket", client=bucket)
    bucket.error = OSError("bucket unreachable")
    with pytest.raises(OSError):
        totals.add("2026-12-28", "visit")

    bucket.error = None
    totals.add("2026-12-28", "approved")

    assert totals.read() == {"2026-12-28": {"visit": 1, "approved": 1}}


def test_a_slow_bucket_holds_one_request_not_all():
    bucket = FakeBucket()
    totals = GcsUsageTotals("bucket", client=bucket)
    writing, release = threading.Event(), threading.Event()

    def stuck():
        writing.set()
        release.wait(10)

    bucket.before_upload = stuck
    first = threading.Thread(target=totals.add, args=("2026-12-28", "visit"))
    first.start()
    assert writing.wait(10)

    totals.add("2026-12-28", "visit")  # returns while the first one is still writing
    assert first.is_alive()

    release.set()
    first.join(10)
    assert totals.read() == {"2026-12-28": {"visit": 2}}


def test_endless_conflicts_give_up_in_time_and_keep_the_event(monkeypatch):
    monkeypatch.setattr(gcs_usage_totals, "BUDGET_SECONDS", 0.2)
    bucket = FakeBucket()
    totals = GcsUsageTotals("bucket", client=bucket)

    def conflict():
        raise PreconditionFailed("changed")

    bucket.before_upload = conflict
    started = time.monotonic()
    with pytest.raises(PreconditionFailed):
        totals.add("2026-12-28", "visit")
    assert time.monotonic() - started < 2

    bucket.before_upload = lambda: None
    totals.add("2026-12-28", "visit")
    assert totals.read() == {"2026-12-28": {"visit": 2}}


def test_unreadable_totals_are_never_overwritten(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("not json", encoding="utf-8")

    with pytest.raises(json.JSONDecodeError):
        FileUsageTotals(path).add("2026-12-28", "visit")

    assert path.read_text(encoding="utf-8") == "not json"


def test_day_is_the_argentine_one(tmp_path):
    totals = file_totals(tmp_path)
    record = RecordUsage(totals, clock=lambda: datetime(2026, 12, 28, 1, 30, tzinfo=UTC))

    record("visit")

    assert totals.read() == {"2026-12-27": {"visit": 1}}


def test_a_failing_store_only_logs(caplog):
    class Broken:
        def add(self, day, event):
            raise OSError("bucket unreachable")

    with caplog.at_level(logging.WARNING):
        RecordUsage(Broken())("visit")

    assert "usage total not saved (OSError)" in caplog.text
