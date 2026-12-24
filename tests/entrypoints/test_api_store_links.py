"""`PUT /imports/{id}/store-links`: products of the store linked by hand to a supplier code."""

import pytest
from fastapi.testclient import TestClient

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.application.link_store_products import LinkStoreProducts
from pricor.store_update.application.match_store_export import MatchStoreExport

from ..persistence.sessions import Flow
from .test_api_store_match import EXPORT, send

PINZA = {"url_id": "pinza", "variant": []}
SMALL = {"url_id": "arandela", "variant": [{"property": "Medida", "value": "Chica"}]}
LARGE = {"url_id": "arandela", "variant": [{"property": "Medida", "value": "Grande"}]}


@pytest.fixture
def repository():
    return InMemoryImportSessionRepository()


@pytest.fixture
def flow(repository):
    return Flow(repository)


@pytest.fixture
def client(repository, tmp_path):
    database = SqliteDatabase(":memory:")
    app = create_app(ApiDependencies(
        Flow(repository).use_case,
        store_match=MatchStoreExport(repository.get, TiendanubeExportReader(), store_links=database.store_links),
        store_links=LinkStoreProducts(repository.get, database.store_links),
        upload_dir=tmp_path,
    ))  # fmt: skip
    yield TestClient(app, raise_server_exceptions=False)
    database.close()


def link(client, session_id, code, *items):
    return client.put(f"/imports/{session_id}/store-links", json={"supplier_code": code, "items": list(items)})


def linked(body):
    return {
        (pair["row"]["supplier_code"], pair["item"]["row_number"])
        for pair in body["matched"] if "link" in pair["matched_by"]
    }  # fmt: skip


def test_a_link_is_applied_changed_and_removed(client, flow):
    session_id = flow.approved().id
    response = link(client, session_id, "A3", LARGE, SMALL)
    assert (response.status_code, response.json()) == (200, {"supplier_code": "A3", "items": [LARGE, SMALL]})
    assert linked(send(client, session_id).json()) == {("A3", 3), ("A3", 4)}

    link(client, session_id, "A3", PINZA)
    assert linked(send(client, session_id).json()) == {("A3", 5)}

    link(client, session_id, "A3")
    body = send(client, session_id).json()
    assert linked(body) == set()
    reasons = {entry["row"]["supplier_code"]: entry["reason"] for entry in body["unmatched_rows"]}
    assert reasons["A3"] == "several_store_items"


def test_the_next_list_of_the_same_supplier_reuses_it_and_another_supplier_does_not(client, repository):
    link(client, Flow(repository).approved().id, "A2", PINZA)

    assert linked(send(client, Flow(repository).approved().id).json()) == {("A2", 5)}
    assert linked(send(client, Flow(repository, supplier="Otro").approved().id).json()) == set()


def test_a_linked_product_that_left_the_store_is_reported(client, flow):
    session_id = flow.approved().id
    link(client, session_id, "A2", PINZA)
    without = "\n".join(line for line in EXPORT.splitlines() if not line.startswith("pinza"))
    body = send(client, session_id, without).json()

    assert linked(body) == set()
    reasons = {entry["row"]["supplier_code"]: entry["reason"] for entry in body["unmatched_rows"]}
    assert reasons["A2"] == "link_not_in_store"
    assert body["missing_links"] == [{"supplier_code": "A2", **PINZA}]


def test_only_codes_of_an_approved_list_can_be_linked(client, flow):
    assert link(client, flow.ready().id, "A2", PINZA).status_code == 409
    assert link(client, "nothing", "A2", PINZA).status_code == 404
    response = link(client, flow.approved().id, "ZZZ", PINZA)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_input")


@pytest.mark.parametrize(
    "body",
    [
        {"supplier_code": "A2"},
        {"supplier_code": "A2", "items": [{"url_id": "", "variant": []}]},
        {"supplier_code": "A2", "items": [{"url_id": "pinza"}]},
        {"supplier_code": "A2", "items": [PINZA] * 501},
    ],
)
def test_a_malformed_body_is_refused(client, flow, body):
    assert client.put(f"/imports/{flow.approved().id}/store-links", json=body).status_code == 422


def test_without_the_feature_wired_it_says_so(flow):
    client = TestClient(create_app(ApiDependencies(flow.use_case)))
    assert link(client, flow.approved().id, "A2", PINZA).status_code == 409


def test_the_wired_app_offers_it(tmp_path):
    from pricor.entrypoints.wiring import dependencies_from_env

    dependencies = dependencies_from_env({"PRICOR_DB": str(tmp_path / "pricor.db")})
    assert isinstance(dependencies.store_links, LinkStoreProducts)
