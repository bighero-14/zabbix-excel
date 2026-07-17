"""applier.py: DiffPlan実行・依存スキップ・結果集計のテスト（SPEC §5・§9）。"""

from __future__ import annotations

from zbxexcel.api import ZabbixApi
from zbxexcel.applier import apply_plan
from zbxexcel.differ import build_plan
from zbxexcel.model import (
    DesiredConfig, Host, Item, Template, Trigger, WebScenario, WebStep,
)


def _api(fake):
    return ZabbixApi("http://localhost", "tok", transport=fake.transport)


def test_apply_creates_hostgroup_and_host(fake_zabbix):
    cfg = DesiredConfig()
    cfg.hosts.append(Host(
        row=2, operation="", host="web01", visible_name=None, groups="Linux servers",
        templates=None, interface_type="agent", ip="10.0.0.1", dns=None, port="10050",
        use_ip="TRUE", status="enabled", macros_json=None, tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    assert result.failed == []
    assert len(result.succeeded) == 2
    assert any(o["name"] == "Linux servers" for o in fake_zabbix.store["hostgroup"].values())
    assert any(o["host"] == "web01" for o in fake_zabbix.store["host"].values())


def test_apply_deletes_existing_host(fake_zabbix):
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.hosts.append(Host(
        row=2, operation="delete", host="web01", visible_name=None, groups=None,
        templates=None, interface_type=None, ip=None, dns=None, port=None, use_ip=None,
        status=None, macros_json=None, tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    assert len(result.succeeded) == 1
    assert result.failed == []
    assert "100" not in fake_zabbix.store["host"]


def test_apply_partial_failure_skips_dependents(fake_zabbix):
    fake_zabbix.fail_methods["template.create"] = "Template creation forbidden"

    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description=None,
    ))
    cfg.items.append(Item(
        row=2, operation="", template_name="Tmpl1", item_name="CPU load", key="cpu.load",
        type="zabbix_agent", value_type="float", delay="1m", units=None, history=None,
        trends=None, master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    assert result.succeeded == []
    assert len(result.failed) == 2

    failed_by_kind = {a.kind: reason for a, reason in result.failed}
    assert "Template creation forbidden" in failed_by_kind["template"]
    assert "スキップ" in failed_by_kind["item"]


def test_apply_independent_actions_continue_after_failure(fake_zabbix):
    fake_zabbix.fail_methods["template.create"] = "boom"

    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description=None,
    ))
    cfg.hosts.append(Host(
        row=3, operation="", host="web01", visible_name=None, groups=None, templates=None,
        interface_type="agent", ip="10.0.0.1", dns=None, port="10050", use_ip="TRUE",
        status="enabled", macros_json=None, tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    # host作成はtemplate作成に依存しないので成功するはず
    assert any(a.kind == "host" for a in result.succeeded)
    assert any(a.kind == "template" for a, _ in result.failed)


def test_apply_delete_blocked_by_reference_reports_failure(fake_zabbix):
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [], "macros": [],
        "tags": [], "description": "",
    })
    fake_zabbix.fail_methods["template.delete"] = (
        "Template \"Tmpl1\" cannot be deleted, because it is linked to host \"web01\"."
    )

    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="delete", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    assert result.succeeded == []
    assert len(result.failed) == 1
    action, reason = result.failed[0]
    assert "web01" in reason


def test_item_update_succeeds_without_hostid(fake_zabbix):
    """指摘6回帰: item.updateにhostidを含めない（Fakeは実機同様、updateにhostidが
    あると unexpected parameter "hostid" エラーを返す）。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("item", {
        "itemid": "200", "hostid": "50", "key_": "cpu.load", "name": "CPU load",
        "type": "0", "value_type": "0", "delay": "1m", "tags": [],
    })
    cfg = DesiredConfig()
    cfg.items.append(Item(
        row=2, operation="", template_name="Tmpl1", item_name="CPU load", key="cpu.load",
        type="zabbix_agent", value_type="float", delay="2m", units=None, history=None,
        trends=None, master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    update_actions = [a for a in plan.actions if a.kind == "item" and a.op == "update"]
    assert len(update_actions) == 1
    assert update_actions[0].changes == {"delay": ("1m", "2m")}

    result = apply_plan(plan, api)

    assert result.failed == []
    assert fake_zabbix.store["item"]["200"]["delay"] == "2m"


def test_webscenario_update_succeeds_without_hostid(fake_zabbix):
    """指摘6回帰（httptest系統）: httptest.updateにもhostidを含めない。"""
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    fake_zabbix.seed("httptest", {
        "httptestid": "300", "name": "Homepage check", "delay": "60",
        "hosts": [{"hostid": "100", "host": "web01"}], "tags": [],
        "steps": [{"no": "1", "name": "top", "url": "http://example.com",
                    "follow_redirects": "1"}],
    })
    cfg = DesiredConfig()
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check", delay="30",
        agent=None, retries=None, tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="top", url="http://example.com", status_codes=None,
        required_string=None, timeout=None, posts=None, follow_redirects="TRUE",
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    update_actions = [a for a in plan.actions if a.kind == "webscenario" and a.op == "update"]
    assert len(update_actions) == 1

    result = apply_plan(plan, api)

    assert result.failed == []
    assert fake_zabbix.store["httptest"]["300"]["delay"] == "30"


def test_apply_resolves_trigger_dependencies_by_name(fake_zabbix):
    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description=None,
    ))
    cfg.triggers.append(Trigger(
        row=2, operation="", template_name="Tmpl1", trigger_name="Base trigger",
        expression="{Tmpl1:cpu.load.last()}>5", priority="2", recovery_expression=None,
        manual_close=None, dependencies_json=None, tags_json=None, description=None,
    ))
    cfg.triggers.append(Trigger(
        row=3, operation="", template_name="Tmpl1", trigger_name="Dependent trigger",
        expression="{Tmpl1:mem.used.last()}>5", priority="3", recovery_expression=None,
        manual_close=None,
        dependencies_json='[{"template_name": "Tmpl1", "trigger_name": "Base trigger"}]',
        tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)
    plan = build_plan(cfg, api)

    result = apply_plan(plan, api)

    assert result.failed == []
    triggers = list(fake_zabbix.store["trigger"].values())
    base = next(t for t in triggers if t["description"] == "Base trigger")
    dependent = next(t for t in triggers if t["description"] == "Dependent trigger")
    assert dependent["dependencies"] == [{"triggerid": base["triggerid"]}]
