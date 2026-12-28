from pricor.entrypoints.wiring import usage_totals_from_env, workspace_app_from_env
from pricor.usage.adapters.file_usage_totals import FileUsageTotals
from pricor.usage.adapters.gcs_usage_totals import GcsUsageTotals

from .test_workspaces import client_for


def test_totals_live_in_the_workspaces_bucket_when_there_is_one(tmp_path):
    assert isinstance(usage_totals_from_env({"PRICOR_WORKSPACES_BUCKET": "b"}, tmp_path), GcsUsageTotals)
    assert isinstance(usage_totals_from_env({}, tmp_path), FileUsageTotals)


def test_hosted_app_keeps_visits_and_sign_ups(tmp_path):
    env = {"PRICOR_WORKSPACES_DIR": str(tmp_path)}
    client = client_for(workspace_app_from_env(env, tmp_path))

    assert client.post("/events", json={"event": "visit"}).status_code == 204
    registered = client.post(
        "/workspace/sign-up", json={"email": "ada@example.com", "password": "a-long-password"}
    )
    assert registered.status_code < 300

    (day,) = FileUsageTotals(tmp_path / "_usage.json").read().values()
    assert day == {"visit": 1, "account_created": 1}
