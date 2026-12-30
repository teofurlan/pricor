"""Two servers on one bucket: neither can undo a workspace change the other one stored."""

import asyncio
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

import pytest

from pricor.entrypoints.workspaces import (
    COOKIE_NAME,
    OpenWorkspace,
    WorkspaceDispatcher,
    WorkspaceRegistry,
    WorkspaceRestoreError,
    create_workspace_app,
)
from pricor.workspaces.ports.workspace_backup import BackupConflictError

from .test_api import ROWS, csv_bytes, upload
from .test_workspace_two_servers import SharedBackup
from .test_workspaces import client_for, key_of, new_workspace, opener, public_dependencies


class Bucket(SharedBackup):
    """Also fails downloads alone, and can pause a version check or a finished upload."""

    fail_restore = False
    before_version = None  # runs once, with the answer already read
    after_save = None  # runs once, with the file already stored

    def version(self, key: str) -> int | None:
        hook, self.before_version = self.before_version, None
        answer = super().version(key)
        if hook is not None:
            hook(key)
        return answer

    def restore(self, key: str, target: Path) -> int | None:
        if self.fail_restore:
            raise OSError("download failed")
        return super().restore(key, target)

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        version = super().save(key, source, expected)
        hook, self.after_save = self.after_save, None
        if hook is not None:
            hook()
        return version


class Server(NamedTuple):
    app: object
    registry: WorkspaceRegistry
    directory: Path


def server(tmp_path: Path, name: str, backup: Bucket) -> Server:
    directory = tmp_path / name
    registry = WorkspaceRegistry(directory, opener(), backup)
    return Server(create_workspace_app(public_dependencies(), registry), registry, directory)


def visitor(of: Server, token: str):
    client = client_for(of.app)
    client.cookies.set(COOKIE_NAME, token)
    return client


def imports(client) -> set[str]:
    response = client.get("/imports")
    assert response.status_code == 200, response.json()
    return {item["id"] for item in response.json()["imports"]}


def change(client) -> str:
    response = upload(client)
    assert response.status_code == 201, response.json()
    return response.json()["id"]


def stored_imports(tmp_path: Path, backup: Bucket, token: str) -> int:
    copy = tmp_path / "stored-copy.sqlite"
    copy.write_bytes(backup.saved[key_of(token)])
    with closing(sqlite3.connect(copy)) as connection:
        return connection.execute("select count(*) from sessions").fetchone()[0]


class Shared(NamedTuple):
    backup: Bucket
    a: Server
    b: Server
    token: str
    on_a: object
    on_b: object
    first: str


@pytest.fixture
def shared(tmp_path: Path) -> Shared:
    """One workspace with an import, open on both servers."""
    backup = Bucket()
    a, b = server(tmp_path, "a", backup), server(tmp_path, "b", backup)
    on_a = client_for(a.app)
    token = new_workspace(on_a)
    first = change(on_a)
    on_b = visitor(b, token)
    assert imports(on_b) == {first}
    return Shared(backup, a, b, token, on_a, on_b, first)


def delete_on_a(shared: Shared) -> None:
    response = shared.on_a.post("/workspace/delete", json={"token": shared.token})
    assert response.status_code == 200, response.json()


def assert_gone_on_b(shared: Shared) -> None:
    assert upload(shared.on_b).status_code == 401
    assert shared.on_b.get("/workspace/current").status_code == 404
    assert key_of(shared.token) not in shared.backup.saved
    assert not (shared.b.directory / f"{key_of(shared.token)}.sqlite").exists()


def test_a_workspace_deleted_on_one_server_does_not_open_on_the_other(shared):
    delete_on_a(shared)

    assert shared.on_b.get("/imports").status_code == 401
    assert_gone_on_b(shared)


def test_a_workspace_deleted_while_the_other_server_uses_it_is_not_uploaded_again(shared):
    lease = shared.b.registry.acquire(shared.token)
    delete_on_a(shared)

    shared.b.registry._mark_used(lease)
    with pytest.raises(BackupConflictError):
        shared.b.registry.backup_quietly(lease)
    assert shared.on_b.get("/imports").status_code == 401
    assert key_of(shared.token) not in shared.backup.saved
    shared.b.registry.release(lease)

    assert_gone_on_b(shared)


def test_the_old_link_of_a_password_reset_stops_working_on_the_other_server(shared):
    with shared.a.registry.freeze_and_clone(shared.token):
        pass

    assert_gone_on_b(shared)


def test_a_change_on_one_server_is_seen_by_the_next_request_on_the_other(shared):
    second = change(shared.on_a)

    assert imports(shared.on_b) == {shared.first, second}


def ndjson_upload(client):
    return client.post(
        "/imports",
        files={"file": ("lista.csv", csv_bytes(ROWS), "text/csv")},
        data={"supplier_name": "Ferreteria Ejemplo"},
        headers={"Accept": "application/x-ndjson"},
    )


def test_the_second_of_two_changes_made_at_once_is_refused(shared, tmp_path):
    on_a_import: list[str] = []
    shared.backup.before_save = lambda: on_a_import.append(change(shared.on_a))

    refused = upload(shared.on_b)

    assert refused.status_code == 409
    assert refused.json()["error"] == {
        "code": "workspace_conflict",
        "message": "the workspace changed on another server; nothing was saved, please try again",
    }
    assert refused.headers["cache-control"] == "no-store"
    assert stored_imports(tmp_path, shared.backup, shared.token) == 2
    assert imports(shared.on_b) == {shared.first, *on_a_import}
    change(shared.on_b)
    assert stored_imports(tmp_path, shared.backup, shared.token) == 3


def test_a_refused_change_is_not_shown_while_the_bucket_cannot_be_asked(shared):
    shared.backup.before_save = lambda: change(shared.on_a)
    assert upload(shared.on_b).status_code == 409
    shared.backup.down = True

    assert shared.on_b.get("/imports").status_code == 503


def test_a_refused_progress_stream_ends_with_an_error_event(shared, tmp_path):
    shared.backup.before_save = lambda: change(shared.on_a)

    response = ndjson_upload(shared.on_b)

    events = [json.loads(line) for line in response.text.splitlines()]
    assert [event["type"] for event in events[-2:]] == ["result", "error"]
    assert events[-1]["status"] == 409
    assert events[-1]["error"]["code"] == "workspace_conflict"
    assert stored_imports(tmp_path, shared.backup, shared.token) == 2


def test_a_progress_stream_is_uploaded_when_it_ends(shared, tmp_path):
    response = ndjson_upload(shared.on_b)

    assert json.loads(response.text.splitlines()[-1])["type"] == "result"
    assert stored_imports(tmp_path, shared.backup, shared.token) == 2


def test_a_request_during_this_servers_own_upload_is_not_refused(shared):
    stored, asked = threading.Event(), threading.Event()

    def pause() -> None:
        shared.backup.before_version = lambda key: asked.set()
        stored.set()
        assert asked.wait(5.0)

    shared.backup.after_save = pause
    restores = len(shared.backup.restores)
    with ThreadPoolExecutor(2) as pool:
        uploading = pool.submit(change, visitor(shared.a, shared.token))
        assert stored.wait(5.0)
        reading = pool.submit(imports, shared.on_a)
        second = uploading.result(10)
        assert reading.result(10) >= {shared.first, second}
    assert len(shared.backup.restores) == restores


def test_a_version_read_before_this_servers_own_upload_is_not_a_change(shared):
    read, uploaded = threading.Event(), threading.Event()

    def pause(key: str) -> None:
        read.set()
        assert uploaded.wait(5.0)

    lease = shared.a.registry.acquire(shared.token)
    restores = len(shared.backup.restores)
    with ThreadPoolExecutor(1) as pool:
        shared.backup.before_version = pause
        reading = pool.submit(imports, shared.on_a)
        assert read.wait(5.0)
        shared.a.registry.save(lease)
        uploaded.set()
        assert reading.result(10) == {shared.first}
    shared.a.registry.release(lease)
    assert len(shared.backup.restores) == restores


def test_another_servers_change_waits_until_the_workspace_is_released(shared):
    lease = shared.b.registry.acquire(shared.token)
    second = change(shared.on_a)

    busy = shared.on_b.get("/imports")

    assert busy.status_code == 503
    assert busy.json()["error"]["code"] == "workspace_busy"
    shared.b.registry.release(lease)
    assert imports(shared.on_b) == {shared.first, second}


@pytest.mark.parametrize("copy", ["none", "out of date"])
def test_a_failed_download_is_an_error_and_the_next_request_tries_again(shared, tmp_path, copy):
    if copy == "none":
        other, client = server(tmp_path, "c", shared.backup), None
        client = visitor(other, shared.token)
    else:
        client = shared.on_b
        change(shared.on_a)
    shared.backup.fail_restore = True

    for path in ("/workspace", "/imports"):
        response = client.get(path)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "workspace_unavailable"
        assert "set-cookie" not in response.headers

    shared.backup.fail_restore = False
    assert imports(client) >= {shared.first}
    assert client.get("/workspace").json()["link"].endswith(shared.token)


def test_an_unreachable_bucket_keeps_an_open_workspace_working(shared, tmp_path):
    shared.backup.down = True

    assert imports(shared.on_b) == {shared.first}
    change(shared.on_b)

    shared.backup.down = False
    change(shared.on_b)
    assert stored_imports(tmp_path, shared.backup, shared.token) == 3


def test_a_slow_version_check_does_not_block_another_workspace(shared):
    other = client_for(shared.b.app)
    new_workspace(other)
    checking, finish = threading.Event(), threading.Event()

    def pause(key: str) -> None:
        checking.set()
        assert finish.wait(5.0)

    with ThreadPoolExecutor(2) as pool:
        shared.backup.before_version = pause
        slow = pool.submit(imports, shared.on_b)
        assert checking.wait(5.0)
        try:
            assert pool.submit(imports, other).result(3.0) == set()
        finally:
            finish.set()
        assert slow.result(10) == {shared.first}


def test_a_rotation_starts_from_the_stored_copy(shared, tmp_path):
    second = change(shared.on_a)

    with shared.b.registry.freeze_and_clone(shared.token) as new_token:
        pass

    assert imports(visitor(shared.b, new_token)) == {shared.first, second}


def test_a_rotation_of_a_workspace_deleted_elsewhere_gives_an_empty_one(shared):
    delete_on_a(shared)

    with shared.b.registry.freeze_and_clone(shared.token) as new_token:
        pass

    assert imports(visitor(shared.b, new_token)) == set()


def test_a_rotation_is_refused_when_the_stored_copy_cannot_be_checked(shared):
    shared.backup.down = True

    with pytest.raises(WorkspaceRestoreError):
        with shared.b.registry.freeze_and_clone(shared.token):
            pass

    shared.backup.down = False
    assert imports(shared.on_b) == {shared.first}


# -- held answers -----------------------------------------------------------------


def start(status: int, *headers: tuple[bytes, bytes]) -> dict:
    return {"type": "http.response.start", "status": status, "headers": list(headers)}


def body(data: bytes, more: bool = False) -> dict:
    return {"type": "http.response.body", "body": data, "more_body": more}


ANSWERS = {
    "no content": [start(204), body(b"")],
    "file download": [
        start(
            200,
            (b"content-type", b"text/csv"),
            (b"content-disposition", b'attachment; filename="lista.csv"'),
        ),
        body(b"a,b\n", more=True),
        body(b"1,2\n", more=True),
        body(b""),
    ],
}


def post_through_dispatcher(tmp_path: Path, answer: list[dict], backup: Bucket, on_start=None):
    """The messages the server receives for a change that the workspace answers with `answer`."""

    async def workspace_app(scope, receive, send):
        for message in answer:
            await send(message)

    registry = WorkspaceRegistry(
        tmp_path / "w", lambda path: OpenWorkspace(workspace_app, lambda: None), backup
    )
    path = tmp_path / "w"
    path.mkdir()
    token = "t" * 43
    (path / f"{key_of(token)}.sqlite").touch()
    sent: list[tuple[int, dict]] = []

    async def send(message):
        sent.append((len(backup.saves), message))

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/imports/export",
        "query_string": b"",
        "headers": [(b"cookie", f"{COOKIE_NAME}={token}".encode())],
    }
    asyncio.run(WorkspaceDispatcher(None, registry)(scope, receive, send))
    return sent


@pytest.mark.parametrize("answer", ANSWERS.values(), ids=ANSWERS)
def test_a_held_answer_is_sent_unchanged_after_the_upload(tmp_path, answer):
    sent = post_through_dispatcher(tmp_path, answer, Bucket())

    assert [message for _, message in sent] == answer
    assert [saves for saves, _ in sent] == [1] * len(answer)


def test_a_refused_change_sends_nothing_of_the_held_answer(tmp_path):
    backup = Bucket()
    backup.always_conflict = True

    sent = post_through_dispatcher(tmp_path, ANSWERS["file download"], backup)

    assert [message["type"] for _, message in sent] == ["http.response.start", "http.response.body"]
    assert sent[0][1]["status"] == 409


def test_unknown_links_leave_nothing_in_memory(tmp_path):
    registry = WorkspaceRegistry(tmp_path / "a", opener(), Bucket())

    for number in range(3):
        assert registry.exists(f"{number}" * 43) is False

    assert registry._copies == {}
