from __future__ import annotations

import base64

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.report import ReportBiAdapter
from control_plane.delivery.deployer.planner import desired_report_state, report_definition_preview
from tests.logging_fake import FakeGrafana
from tests.report_fake import FakeMetabase
from tests.support import valid_report_asset


def make_adapter(
    grafana: FakeGrafana,
    metabase: FakeMetabase,
    **kwargs,
) -> ReportBiAdapter:
    return ReportBiAdapter(
        grafana_url="http://grafana.test",
        metabase_url="http://metabase.test",
        grafana_username="admin",
        grafana_password="secret-grafana-password",
        metabase_username="admin@data-platform.local",
        metabase_password="secret-metabase-password",
        grafana_transport=httpx.MockTransport(grafana),
        metabase_transport=httpx.MockTransport(metabase),
        timeout=1.0,
        **kwargs,
    )


def test_report_desired_state_dashboard_and_question_validation():
    asset = valid_report_asset()
    state = desired_report_state(asset)
    assert state["format"] == "dashboard"
    assert state["resource"] == "grafana_dashboard"
    dashboard = state["dashboard"]
    assert dashboard["uid"].startswith("cp-report-")
    assert len(dashboard["uid"]) <= 40
    assert dashboard["folderTitle"] == "Platform"
    assert dashboard["schemaVersion"] == 39
    assert dashboard["title"] == "Orders Report - orders"
    assert "report" in dashboard["tags"]
    assert "semantic-model:orders" in dashboard["tags"]
    assert "format:dashboard" in dashboard["tags"]
    assert "audience:platform" in dashboard["tags"]
    assert "owner:orders-team" in dashboard["tags"]
    content = dashboard["panels"][0]["options"]["content"]
    assert "orders" in content
    assert "0 6 * * *" in content
    assert "dashboard" in content
    assert "platform" in content
    assert "CONTRACT-ORDERS-REPORT" in content
    assert desired_report_state(asset) == state

    export = valid_report_asset(
        configuration={
            "semanticModel": "orders",
            "refreshSchedule": "0 6 * * *",
            "format": "export",
            "audience": "finance",
        }
    )
    export_state = desired_report_state(export)
    assert export_state["resource"] == "grafana_dashboard"
    assert export_state["format"] == "export"
    assert "audience:finance" in export_state["dashboard"]["tags"]

    question = valid_report_asset(
        configuration={
            "semanticModel": "trips",
            "refreshSchedule": "0 * * * *",
            "format": "question",
            "audience": "analyst",
            "query": "SELECT MEASURE(trips.count) AS trips FROM trips",
        }
    )
    q_state = desired_report_state(question)
    assert q_state["format"] == "question"
    assert q_state["resource"] == "metabase_card"
    card = q_state["card"]
    assert card["name"] == "Orders Report - trips"
    assert card["display"] == "table"
    assert card["databaseName"] == "Cube semantic layer"
    assert card["query"] == "SELECT MEASURE(trips.count) AS trips FROM trips"
    assert "0 * * * *" in card["description"]
    assert "analyst" in card["description"]
    assert "CONTRACT-ORDERS-REPORT" in card["description"]
    assert "product-orders-runtime" in card["description"]
    assert desired_report_state(question) == q_state

    for bad_config in (
        {
            "semanticModel": "orders",
            "refreshSchedule": "0 6 * * *",
            "format": "question",
        },
        {
            "semanticModel": "orders",
            "refreshSchedule": "0 6 * * *",
            "format": "question",
            "query": "   ",
        },
        {
            "semanticModel": "orders",
            "refreshSchedule": "0 6 * * *",
            "format": "unknown",
        },
        {"semanticModel": "", "refreshSchedule": "0 6 * * *"},
        {"semanticModel": "orders", "refreshSchedule": "  "},
        {
            "semanticModel": "orders",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "audience": "   ",
        },
    ):
        with pytest.raises(ValidationError):
            desired_report_state(valid_report_asset(configuration=bad_config))


def test_report_adapter_grafana_dashboard_converges_updates_rolls_back():
    grafana = FakeGrafana()
    metabase = FakeMetabase()
    adapter = make_adapter(grafana, metabase)
    asset = valid_report_asset()
    desired = desired_report_state(asset)
    token = "sp-secret-token-value"

    assert adapter.observe(asset, token=token) is None
    created = adapter.converge(desired, None, token=token)
    assert created == desired
    uid = desired["dashboard"]["uid"]
    dashboard = grafana.dashboards[uid]
    assert dashboard["title"] == "Orders Report - orders"
    assert dashboard["tags"] == desired["dashboard"]["tags"]
    assert grafana.folder_by_uid[uid] == "Platform"
    expected_auth = "Basic " + base64.b64encode(
        b"admin:secret-grafana-password"
    ).decode()
    assert any(
        req["headers"].get("authorization") == expected_auth
        for req in grafana.requests
    )
    assert all(
        req["headers"].get("authorization") != f"Bearer {token}"
        for req in grafana.requests
    )
    assert metabase.requests == []
    assert adapter.observe(asset, token=token) == desired

    grafana_writes = grafana.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert grafana.writes == grafana_writes

    updated_asset = valid_report_asset(
        name="Orders Report V2",
        owner="platform-team",
        configuration={
            "semanticModel": "orders",
            "refreshSchedule": "0 12 * * *",
            "format": "dashboard",
            "audience": "finance",
        },
    )
    updated = desired_report_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    assert grafana.dashboards[uid]["title"] == "Orders Report V2 - orders"
    assert "audience:finance" in grafana.dashboards[uid]["tags"]
    assert "0 12 * * *" in grafana.dashboards[uid]["panels"][0]["options"]["content"]
    assert adapter.observe(updated_asset, token=token) == updated

    assert adapter.converge(desired, updated, token=token) == desired
    assert grafana.dashboards[uid]["title"] == "Orders Report - orders"
    assert adapter.observe(asset, token=token) == desired
    assert adapter.converge(None, desired, token=token) is None
    assert grafana.dashboards == {}
    assert adapter.observe(asset, token=token) is None


def test_report_adapter_metabase_question_converges_updates_rolls_back():
    grafana = FakeGrafana()
    metabase = FakeMetabase()
    adapter = make_adapter(grafana, metabase)
    asset = valid_report_asset(
        configuration={
            "semanticModel": "trips",
            "refreshSchedule": "0 * * * *",
            "format": "question",
            "audience": "analyst",
            "query": "SELECT MEASURE(trips.count) AS trips FROM trips",
        }
    )
    desired = desired_report_state(asset)
    token = "sp-secret-token-value"

    assert adapter.observe(asset, token=token) is None
    created = adapter.converge(desired, None, token=token)
    assert created == desired
    card = next(iter(metabase.cards.values()))
    assert card["name"] == "Orders Report - trips"
    assert card["display"] == "table"
    assert card["dataset_query"] == {
        "database": 2,
        "lib/type": "mbql/query",
        "stages": [
            {
                "lib/type": "mbql.stage/native",
                "native": "SELECT MEASURE(trips.count) AS trips FROM trips",
            }
        ],
    }
    assert (
        card["description"] == desired["card"]["description"]
    )
    assert any(
        req["headers"].get("x-metabase-session") == "mb-session-1"
        for req in metabase.requests
        if req["path"] != "/api/session"
    )
    assert any(req["path"] == "/api/session" for req in metabase.requests)
    assert all(
        req["headers"].get("authorization") != f"Bearer {token}"
        for req in metabase.requests
    )
    assert grafana.requests == []
    assert adapter.observe(asset, token=token) == desired

    writes = metabase.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert metabase.writes == writes

    updated_asset = valid_report_asset(
        name="Orders Report V2",
        owner="platform-team",
        configuration={
            "semanticModel": "trips",
            "refreshSchedule": "0 12 * * *",
            "format": "question",
            "audience": "finance",
            "query": "SELECT MEASURE(trips.revenue) AS revenue FROM trips",
        },
    )
    updated = desired_report_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    card = next(iter(metabase.cards.values()))
    assert card["name"] == "Orders Report V2 - trips"
    assert card["dataset_query"]["stages"][0]["native"] == (
        "SELECT MEASURE(trips.revenue) AS revenue FROM trips"
    )
    assert "finance" in card["description"]
    assert adapter.observe(updated_asset, token=token) == updated

    assert adapter.converge(desired, updated, token=token) == desired
    card = next(iter(metabase.cards.values()))
    assert card["name"] == "Orders Report - trips"
    assert adapter.observe(asset, token=token) == desired
    assert adapter.converge(None, desired, token=token) is None
    assert metabase.cards == {}
    assert adapter.observe(asset, token=token) is None


def test_report_adapter_format_switch_and_fail_closed_without_leaking_credentials():
    grafana = FakeGrafana()
    metabase = FakeMetabase()
    adapter = make_adapter(grafana, metabase)
    dashboard_asset = valid_report_asset()
    dashboard_state = desired_report_state(dashboard_asset)
    adapter.converge(dashboard_state, None, token="sp-token")
    assert len(grafana.dashboards) == 1

    question_asset = valid_report_asset(
        configuration={
            "semanticModel": "trips",
            "refreshSchedule": "0 * * * *",
            "format": "question",
            "query": "SELECT 1 AS probe",
        }
    )
    question_state = desired_report_state(question_asset)
    switched = adapter.converge(question_state, dashboard_state, token="sp-token")
    assert switched == question_state
    assert grafana.dashboards == {}
    assert len(metabase.cards) == 1

    secrets = (
        "secret-grafana-password",
        "secret-metabase-password",
        "sp-token",
        "SELECT 1 AS probe",
    )
    grafana.down = True
    with pytest.raises(DomainError) as grafana_exc:
        adapter.observe(dashboard_asset, token="sp-token")
    assert grafana_exc.value.status_code == 503
    assert grafana_exc.value.code == "adapter_unavailable"
    for value in secrets:
        assert value not in grafana_exc.value.detail
    grafana.down = False
    grafana.reject_auth = True
    with pytest.raises(DomainError) as grafana_auth:
        adapter.observe(dashboard_asset, token="sp-token")
    assert grafana_auth.value.status_code == 503
    assert grafana_auth.value.code == "adapter_unavailable"
    grafana.reject_auth = False

    adapter2 = make_adapter(FakeGrafana(), metabase)
    metabase.reject_auth = True
    with pytest.raises(DomainError) as metabase_auth:
        adapter2.observe(question_asset, token="sp-token")
    assert metabase_auth.value.status_code == 503
    assert metabase_auth.value.code == "adapter_unavailable"
    for value in secrets:
        assert value not in metabase_auth.value.detail
    metabase.reject_auth = False
    metabase.down = True
    with pytest.raises(DomainError) as metabase_down:
        adapter2.observe(question_asset, token="sp-token")
    assert metabase_down.value.status_code == 503
    assert metabase_down.value.code == "adapter_unavailable"


def test_report_structured_dashboard_sql_panels_filters_preview_and_guards():
    structured = valid_report_asset(
        configuration={
            "semanticModel": "zava_sales",
            "dataset": "platform.zava_gold.fact_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "audience": "executives",
            "metrics": ["net_sales", "gross_profit"],
            "dimensions": ["store_name", "month"],
            "filters": ["store=West", "category"],
            "panels": [
                {"title": "Net sales", "visual": "stat", "metric": "net_sales"},
                {
                    "title": "Sales trend",
                    "visual": "line",
                    "metric": "net_sales",
                    "dimension": "month",
                },
            ],
        }
    )
    state = desired_report_state(structured)
    dashboard = state["dashboard"]
    assert "dataset:platform.zava_gold.fact_sales" in dashboard["tags"]
    assert "metric:net_sales" in dashboard["tags"]
    assert "dimension:store_name" in dashboard["tags"]
    assert "filter:store" in dashboard["tags"]
    assert dashboard["refresh"] == "1d"
    variables = {item["name"]: item for item in dashboard["templating"]["list"]}
    assert variables["store"]["query"] == "West"
    assert "category" in variables
    data_panels = dashboard["panels"][1:]
    assert [panel["title"] for panel in data_panels] == ["Net sales", "Sales trend"]
    assert all(panel["datasource"]["uid"] == "cube-sql" for panel in data_panels)
    assert data_panels[0]["targets"][0]["rawSql"] == (
        "SELECT MEASURE(zava_sales.net_sales) AS net_sales FROM zava_sales "
        "WHERE store = 'West'"
    )
    assert data_panels[1]["targets"][0]["rawSql"] == (
        "SELECT month, MEASURE(zava_sales.net_sales) AS net_sales FROM zava_sales "
        "WHERE store = 'West' GROUP BY 1"
    )
    preview = report_definition_preview(structured)
    assert preview["valid"] is True
    assert preview["dataset"] == "platform.zava_gold.fact_sales"
    assert preview["panelCount"] == 2
    assert preview["queryPreview"][0]["title"] == "Net sales"
    assert "MEASURE(zava_sales.net_sales)" in preview["queryPreview"][0]["query"]

    generated = valid_report_asset(
        configuration={
            "semanticModel": "zava_sales",
            "dataset": "platform.zava_gold.fact_sales",
            "refreshSchedule": "0 * * * *",
            "format": "question",
            "metrics": ["net_sales"],
            "dimensions": ["store_name"],
        }
    )
    q_state = desired_report_state(generated)
    assert q_state["card"]["query"] == (
        "SELECT store_name, MEASURE(zava_sales.net_sales) AS net_sales "
        "FROM zava_sales GROUP BY 1"
    )
    assert report_definition_preview(generated)["queryPreview"][0]["query"] == q_state["card"]["query"]

    for bad_config in (
        {
            "semanticModel": "zava_sales",
            "dataset": "platform.zava_silver.orders",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
        },
        {
            "semanticModel": "zava_sales",
            "dataset": "platform.zava_bronze.orders",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
        },
        {
            "semanticModel": "zava_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "metrics": ["net_sales; DROP TABLE x"],
        },
        {
            "semanticModel": "zava_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "dimensions": ["store-name"],
        },
        {
            "semanticModel": "zava_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "filters": ["store=West; DROP TABLE x"],
        },
        {
            "semanticModel": "zava_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "panels": [{"visual": "stat", "metric": "net_sales"}],
        },
    ):
        with pytest.raises(ValidationError):
            desired_report_state(valid_report_asset(configuration=bad_config))
