import json
import logging
from datetime import UTC, datetime

import pytest
from google.api_core.exceptions import PreconditionFailed

from pricor.usage.adapters.file_usage_totals import FileUsageTotals
from pricor.usage.adapters.gcs_usage_totals import GcsUsageTotals
from pricor.usage.application.record_usage import RecordUsage


class FakeBlob:
    def __init__(self, bucket):
        self._bucket = bucket
        self.generation = bucket.generation

    def download_as_bytes(self, *, if_generation_match, timeout):
        if if_generation_match != self._bucket.generation:
            raise PreconditionFailed("changed")
        return self._bucket.data

    def upload_from_string(self, data, *, content_type, if_generation_match, timeout):
        self._bucket.before_upload()
        if if_generation_match != self._bucket.generation:
            raise PreconditionFailed("changed")
        self._bucket.data = data.encode()
        self._bucket.generation += 1


class FakeBucket:
    def __init__(self):
        self.data = b""
        self.generation = 0
        self.before_upload = lambda: None

    def bucket(self, name):
        return self

    def get_blob(self, name, *, timeout):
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
