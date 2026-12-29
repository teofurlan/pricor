from datetime import UTC, datetime, timedelta

from pricor.workspaces.application.expire_anonymous_workspaces import (
    MAX_DELETIONS,
    ExpireAnonymousWorkspaces,
)
from pricor.workspaces.ports.workspace_backup import StoredWorkspace

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class FakeBackup:
    def __init__(self, ages_in_days: dict[str, float]):
        self.copies = {
            key: StoredWorkspace(key, NOW - timedelta(days=age), (1, 1)) for key, age in ages_in_days.items()
        }
        self.changed: set[str] = set()
        self.listings = 0

    def stored(self):
        self.listings += 1
        return list(self.copies.values())

    def delete_unchanged(self, stored):
        if stored.key in self.changed:
            return False
        del self.copies[stored.key]
        return True


class Clock:
    now = NOW

    def __call__(self):
        return self.now


def expire(backup, linked=frozenset(), forgotten=None, clock=None):
    return ExpireAnonymousWorkspaces(
        backup,
        linked if callable(linked) else lambda: linked,
        (forgotten if forgotten is not None else []).append,
        clock=clock or Clock(),
    )


def test_only_workspaces_unused_for_more_than_90_days_are_deleted():
    backup = FakeBackup({"old": 90.01, "limit": 90, "recent": 5})
    forgotten: list[str] = []

    expire(backup, forgotten=forgotten)()

    assert set(backup.copies) == {"limit", "recent"}
    assert forgotten == ["old"]


def test_a_workspace_with_an_account_never_expires():
    backup = FakeBackup({"mine": 900, "anonymous": 900})

    expire(backup, linked=frozenset({"mine"}))()

    assert set(backup.copies) == {"mine"}


def test_nothing_is_deleted_when_the_accounts_are_unknown(caplog):
    def broken():
        raise OSError("bucket unreachable")

    for linked in (lambda: None, broken):
        backup = FakeBackup({"old": 900})
        caplog.clear()

        expire(backup, linked=linked)()

        assert set(backup.copies) == {"old"}
        assert "expired workspaces not deleted" in caplog.text


def test_a_workspace_used_after_the_listing_is_kept():
    backup = FakeBackup({"back": 200})
    backup.changed.add("back")
    forgotten: list[str] = []

    expire(backup, forgotten=forgotten)()

    assert set(backup.copies) == {"back"}
    assert forgotten == []


def test_it_sweeps_once_a_day():
    backup, clock = FakeBackup({}), Clock()
    sweep = expire(backup, clock=clock)

    sweep()
    clock.now = NOW + timedelta(hours=23)
    sweep()
    assert backup.listings == 1

    clock.now = NOW + timedelta(hours=24)
    sweep()
    assert backup.listings == 2


def test_one_sweep_deletes_a_limited_number():
    backup = FakeBackup({f"old-{n}": 100 for n in range(MAX_DELETIONS + 3)})

    expire(backup)()

    assert len(backup.copies) == 3
