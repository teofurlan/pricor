"""Listing and discarding imports the user left halfway."""

import pytest

from pricor.importing.ports.import_session_repository import SessionNotFoundError
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError

from ..persistence.sessions import Flow


def test_unfinished_imports_are_listed():
    flow = Flow()
    session = flow.start()

    assert [item.id for item in flow.use_case.list_unfinished()] == [session.id]


def test_the_default_limit_is_twenty():
    flow = Flow()
    for _ in range(21):
        flow.start()

    assert len(flow.use_case.list_unfinished()) == 20
    assert len(flow.use_case.list_unfinished(limit=50)) == 21


@pytest.mark.parametrize("limit", [0, 51, -1])
def test_a_limit_outside_1_to_50_is_refused(limit):
    with pytest.raises(InvalidInputError):
        Flow().use_case.list_unfinished(limit=limit)


def test_discard_removes_an_unfinished_import():
    flow = Flow()
    session = flow.start()

    flow.use_case.discard(session.id)

    with pytest.raises(SessionNotFoundError):
        flow.use_case.get(session.id)


def test_an_approved_import_cannot_be_discarded():
    flow = Flow()
    approved = flow.approved()

    with pytest.raises(InvalidOperationError):
        flow.use_case.discard(approved.id)

    assert flow.use_case.get(approved.id).approved
