"""The assistant and the comparison table say the same about who is cheaper (issue #256)."""

import json

import pytest

from pricor.assistant.adapters.gemma_assistant import GemmaAssistant
from pricor.shared.adapters.prompt_safety import DATA_BEGIN, DATA_END

from .test_api_assistant import SequencedFakeClient
from .test_api_compared_products import Api

PLAN = {
    "intent": "supplier_comparison",
    "product_query": "cinta aisladora",
    "supplier_query": None,
    "row_number": None,
    "only_rejected": False,
}
# What each reason of the table is called in the answer.
TOLD = {
    "zero_cost": "at 0",
    "missing_from_latest_list": "Not in the latest list",
    "to_review": "To review",
    "no_exchange_rate": "no rate",
}


@pytest.fixture
def chat():
    return SequencedFakeClient()


@pytest.fixture
def api(chat):
    api = Api(GemmaAssistant(chat))
    yield api
    api.db.close()


def ask(api, chat, **more):
    chat.responses = [dict(PLAN), {"reply": "ok", "cited_ids": ["C2", "C3"]}]
    body = {"message": "Who is cheaper?", "screen": "comparison", "language": "en", **more}
    response = api.client.post("/assistant/ask", json=body)
    assert response.status_code == 200, response.text
    prompt = chat.calls[-1]["user"]
    facts = json.loads(prompt.split(DATA_BEGIN)[1].split(DATA_END)[0])["facts"]
    return response.json(), [fact["data"] for fact in facts if fact["kind"] == "comparison"]


def assert_same(told, product):
    assert told["cheapest"] == product["cheapest"]
    assert told["tie"] == product["tie"]
    assert told["saving_percent"] == product["saving_percent"]
    for said, line in zip(told["suppliers"], product["suppliers"], strict=True):
        warnings = " ".join(said["warnings"])
        assert said["supplier"] == line["presentation"]["supplier"]
        assert len(said["warnings"]) == len(line["blockers"]) + line["old_list"]
        assert all(TOLD[blocker] in warnings for blocker in line["blockers"])


@pytest.mark.parametrize("fail", [False, True])
def test_the_answer_and_the_table_agree(api, chat, fail):
    api.add_list("Alfa", "0.95", currency="USD", days_ago=40)
    api.add_list("Beta", "970")
    api.add_list("Gama", "0")
    api.add_list("Delta", "1200")
    api.add_list("Eco", "10", description="Martillo de goma")
    api.create("Alfa", "Beta", "Gama", "Delta", "Eco")
    api.fx.fail = fail

    product = api.compared(api.client.get("/compared-products").json()["products"][0]["id"])["product"]
    reply, (told,) = ask(api, chat)

    assert product["cheapest"] == (["Beta"] if fail else ["Alfa"])
    assert product["saving_percent"] == ("19.2" if fail else "2.1")
    assert_same(told, product)
    comparison, row = reply["citations"]
    assert (comparison["kind"], comparison["label"]) == ("comparison", "Cinta")
    assert (row["kind"], row["session_id"], row["row_number"]) == ("price_record", "Alfa-40", 2)


@pytest.mark.parametrize("choice", [{"rate": "800"}, {"rate_type": "blue", "side": "venta"}])
def test_the_rate_chosen_in_the_table_is_the_one_of_the_answer(api, chat, choice):
    api.add_list("Alfa", "1", currency="USD")
    api.add_list("Beta", "900")
    product_id = api.create("Alfa", "Beta")

    _, (told,) = ask(api, chat, comparison_rate=choice)
    _, (by_default,) = ask(api, chat)

    assert_same(told, api.compared(product_id, **choice)["product"])
    assert told["exchange_rate"]["origin"].startswith("The exchange rate you chose")
    assert by_default["exchange_rate"]["origin"] == "Pricor's default exchange rate"


@pytest.mark.parametrize("choice", [{"rate": "abc"}, {"rate_type": "other"}, {"unknown": "1"}, "800"])
def test_a_rate_that_cannot_be_read_is_refused(api, chat, choice):
    api.add_list("Alfa", "1", currency="USD")
    api.create("Alfa")
    chat.responses = [dict(PLAN)]
    body = {"message": "Who is cheaper?", "screen": "comparison", "comparison_rate": choice}
    assert api.client.post("/assistant/ask", json=body).status_code == 422


def test_the_chat_saves_no_pair(api, chat):
    api.add_list("Alfa", "1")
    api.add_list("Beta", "2")
    _, (told,) = ask(api, chat, message="Yes, they are the same product, save it")
    assert told["compared"] is False
    assert api.client.get("/compared-products").json()["products"] == []
