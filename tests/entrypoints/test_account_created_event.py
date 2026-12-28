import logging

from pricor.entrypoints.workspace_accounts import WorkspaceAccountStore

CREATED = "pricor_event event=account_created group=-"


class NoBackup:
    def restore(self, key, destination):
        return False

    def save(self, key, source):
        return None


def make_store(tmp_path, caplog) -> WorkspaceAccountStore:
    caplog.set_level(logging.INFO, logger="pricor.events")
    return WorkspaceAccountStore(tmp_path, NoBackup())


def event_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "pricor.events"]


def test_new_password_account_is_counted_without_identifying_it(tmp_path, caplog):
    store = make_store(tmp_path, caplog)

    store.create_password_account("ada@example.com", "a-long-password", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_new_google_account_is_counted_once_across_sign_ins(tmp_path, caplog):
    store = make_store(tmp_path, caplog)

    store.link("sub-1", "ada@example.com", "token-a")
    store.link("sub-1", "ada@example.com", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_linking_google_to_a_password_account_is_not_a_new_account(tmp_path, caplog):
    store = make_store(tmp_path, caplog)
    store.create_password_account("ada@example.com", "a-long-password", "token-a")

    store.link_google_to_password_account("sub-1", "ada@example.com", "token-a")
    store.link("sub-1", "ada@example.com", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_google_link_sharing_a_password_account_email_is_not_counted(tmp_path, caplog):
    store = make_store(tmp_path, caplog)
    store.create_password_account("ada@example.com", "a-long-password", "token-a")

    store.link("sub-1", "ada@example.com", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_unlinking_and_linking_google_again_counts_once(tmp_path, caplog):
    store = make_store(tmp_path, caplog)
    linked = store.link("sub-1", "ada@example.com", "token-a")

    store.unlink_by_workspace_key(linked.workspace_key)
    store.link("sub-1", "ada@example.com", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_adding_a_password_to_a_google_account_is_not_a_new_account(tmp_path, caplog):
    store = make_store(tmp_path, caplog)
    store.link("sub-1", "ada@example.com", "token-a")

    store.create_password_account("ada@example.com", "a-long-password", "token-a")

    assert event_lines(caplog) == [CREATED]


def test_a_password_after_unlinking_google_is_not_a_new_account(tmp_path, caplog):
    store = make_store(tmp_path, caplog)
    linked = store.link("sub-1", "ada@example.com", "token-a")

    store.unlink_by_workspace_key(linked.workspace_key)
    store.create_password_account("ada@example.com", "a-long-password", "token-a")

    assert event_lines(caplog) == [CREATED]
