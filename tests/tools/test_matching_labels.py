import json
import threading
import urllib.error
import urllib.request

import pytest

from tools.matching.labels import LabelError, Labels
from tools.matching.pool import Case
from tools.matching.products import Product
from tools.matching.server import make_server


def product(source, row, description="LAPIZ 3X20"):
    return Product(source=source, row=row, code=f"C{row}", description=description, brand=None, price="10")


CASES = [
    Case(product("a", 1), (product("b", 5), product("b", 6, "LÁPIZ <b>"))),
    Case(product("a", 2), (product("b", 7),)),
]


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "matching" / "labels.json"
    Labels.create(path, CASES)
    return path


def test_a_new_file_has_every_case_without_an_answer(path):
    labels = Labels.load(path)

    assert labels.cases == CASES
    assert labels.answers == [None, None]


def test_answers_are_saved_as_they_are_given(path):
    labels = Labels.load(path)

    labels.answer(0, ["b#5", "b#6"])
    labels.answer(1, "none")

    assert Labels.load(path).answers == [["b#5", "b#6"], "none"]
    labels.answer(1, "unknown")
    assert Labels.load(path).answers[1] == "unknown"


@pytest.mark.parametrize("answer", ["maybe", [], ["b#7"], ["b#5", "b#5"], None, 3])
def test_an_answer_that_was_not_offered_is_refused(path, answer):
    with pytest.raises(LabelError):
        Labels.load(path).answer(0, answer)
    assert Labels.load(path).answers == [None, None]


def test_existing_labels_are_never_overwritten(path):
    with pytest.raises(FileExistsError):
        Labels.create(path, CASES)


# -- the page --


@pytest.fixture
def url(path):
    server = make_server(Labels.load(path), port=0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def post(url, body, content_type="application/json"):
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": content_type})
    return urllib.request.urlopen(request, timeout=5).status


def test_the_page_shows_the_cases_and_saves_an_answer(url, path):
    assert b"<html" in urllib.request.urlopen(url, timeout=5).read()
    data = json.load(urllib.request.urlopen(f"{url}/cases", timeout=5))
    assert data["cases"][0]["options"][1]["description"] == "LÁPIZ <b>"

    assert post(f"{url}/answer", {"case": 1, "answer": ["b#7"]}) == 204

    assert Labels.load(path).answers == [None, ["b#7"]]


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        ({"case": 9, "answer": "none"}, "application/json"),
        ({"case": -1, "answer": "none"}, "application/json"),
        ({"case": 0, "answer": "maybe"}, "application/json"),
        ({}, "application/json"),
        ({"case": 0, "answer": "none"}, "text/plain"),  # what another site could send
    ],
)
def test_a_bad_answer_is_refused_and_nothing_is_saved(url, path, body, content_type):
    with pytest.raises(urllib.error.HTTPError) as error:
        post(f"{url}/answer", body, content_type)
    assert error.value.code == 400
    assert Labels.load(path).answers == [None, None]
