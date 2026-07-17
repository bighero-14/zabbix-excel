"""differ.py: DiffPlan生成のテスト（SPEC §9 正常系中心）。

exporter.py 単体のテストファイル（test_exporter.py）は SPEC §3 のファイル構成に
含まれていないため、「export → diff で差分なし」（SPEC §9 正常系）は
本ファイルに置く（IMPL_NOTES.md 記載の判断）。
"""

from __future__ import annotations

import pytest

from zbxexcel.api import ZabbixApi
from zbxexcel.differ import DiffError, build_plan
from zbxexcel.excel_io import load_workbook_config
from zbxexcel.exporter import export_to_excel
from zbxexcel.model import (
    DesiredConfig, Host, HostGroup, Item, Template, Trigger, WebScenario, WebStep,
)


def _api(fake):
    return ZabbixApi("http://localhost", "tok", transport=fake.transport)


def _host_row(**kwargs) -> Host:
    base = dict(
        row=2, operation="", host="web01", visible_name=None, groups=None, templates=None,
        interface_type=None, ip=None, dns=None, port=None, use_ip=None, status=None,
        macros_json=None, tags_json=None, description=None,
    )
    base.update(kwargs)
    return Host(**base)


def test_host_create_orders_hostgroup_before_host(fake_zabbix):
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row(groups="Linux servers", interface_type="agent", ip="10.0.0.1",
                                use_ip="TRUE", status="enabled"))

    plan = build_plan(cfg, _api(fake_zabbix))

    kinds = [(a.op, a.kind, a.name) for a in plan.actions]
    assert ("create", "hostgroup", "Linux servers") in kinds
    assert ("create", "host", "web01") in kinds
    hg_index = kinds.index(("create", "hostgroup", "Linux servers"))
    host_index = kinds.index(("create", "host", "web01"))
    assert hg_index < host_index


def test_host_update_ip_only_reports_single_change(fake_zabbix):
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [{"interfaceid": "1", "type": "1", "ip": "10.0.0.1", "dns": "",
                         "port": "10050", "useip": "1", "main": "1"}],
        "groups": [], "parentTemplates": [], "macros": [], "tags": [], "description": "",
    })
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row(ip="10.0.0.2"))

    plan = build_plan(cfg, _api(fake_zabbix))

    host_actions = [a for a in plan.actions if a.kind == "host"]
    assert len(host_actions) == 1
    action = host_actions[0]
    assert action.op == "update"
    assert list(action.changes.keys()) == ["ip"]
    assert action.changes["ip"] == ("10.0.0.1", "10.0.0.2")


def test_template_item_trigger_created_in_order(fake_zabbix):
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
    cfg.triggers.append(Trigger(
        row=2, operation="", template_name="Tmpl1", trigger_name="High CPU",
        expression="{Tmpl1:cpu.load.last()}>5", priority="3", recovery_expression=None,
        manual_close=None, dependencies_json=None, tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    order = [(a.kind, a.name) for a in plan.actions]
    template_idx = order.index(("template", "Tmpl1"))
    item_idx = order.index(("item", "Tmpl1:cpu.load"))
    trigger_idx = order.index(("trigger", "Tmpl1:High CPU"))
    assert template_idx < item_idx < trigger_idx


def test_delete_host_no_action_when_not_exists(fake_zabbix):
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row(operation="delete", host="ghost"))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert not any(a.name == "ghost" for a in plan.actions)


def test_delete_host_creates_delete_action_when_exists(fake_zabbix):
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row(operation="delete", host="web01"))

    plan = build_plan(cfg, _api(fake_zabbix))

    delete_actions = [a for a in plan.actions if a.kind == "host" and a.op == "delete"]
    assert len(delete_actions) == 1
    assert delete_actions[0].meta["id"] == "100"


def test_webscenario_steps_ordered_by_no(fake_zabbix):
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check", delay="60",
        agent=None, retries="1", tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=3, host_or_template="web01", scenario_name="Homepage check", no="2",
        step_name="step2", url="http://example.com/2", status_codes="200",
        required_string=None, timeout="10", posts=None, follow_redirects="TRUE",
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="step1", url="http://example.com/1", status_codes="200",
        required_string=None, timeout="10", posts=None, follow_redirects="TRUE",
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    ws_actions = [a for a in plan.actions if a.kind == "webscenario"]
    assert len(ws_actions) == 1
    steps = ws_actions[0].meta["payload"]["steps"]
    assert [s["no"] for s in steps] == [1, 2]
    assert steps[0]["name"] == "step1"


def test_blank_cell_is_not_compared(fake_zabbix):
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "some description that differs from excel (which leaves it blank)",
    })
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row())  # 全フィールドNone（description含め未管理）

    plan = build_plan(cfg, _api(fake_zabbix))

    assert not any(a.kind == "host" for a in plan.actions)


def test_idempotent_same_state_no_actions(fake_zabbix):
    fake_zabbix.seed("hostgroup", {"groupid": "1", "name": "Linux servers"})
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [{"interfaceid": "1", "type": "1", "ip": "10.0.0.1", "dns": "",
                         "port": "10050", "useip": "1", "main": "1"}],
        "groups": [{"groupid": "1", "name": "Linux servers"}],
        "parentTemplates": [], "macros": [], "tags": [], "description": "",
    })
    cfg = DesiredConfig()
    cfg.hosts.append(_host_row(
        groups="Linux servers", interface_type="agent", ip="10.0.0.1", use_ip="TRUE",
        status="enabled",
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert plan.actions == []


def test_unresolved_template_reference_raises_diff_error(fake_zabbix):
    cfg = DesiredConfig()
    cfg.items.append(Item(
        row=2, operation="", template_name="DoesNotExist", item_name="x", key="x.key",
        type="zabbix_agent", value_type="float", delay="1m", units=None, history=None,
        trends=None, master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))

    with pytest.raises(DiffError) as exc_info:
        build_plan(cfg, _api(fake_zabbix))
    assert any("DoesNotExist" in msg for msg in exc_info.value.errors)


def test_template_group_uses_hostgroup_scope_on_zabbix_6_0():
    from tests.conftest import FakeZabbixApi
    fake = FakeZabbixApi(version="6.0.10")
    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups="Templates",
        macros_json=None, tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake))

    group_actions = [a for a in plan.actions if a.kind == "hostgroup" and a.name == "Templates"]
    assert len(group_actions) == 1
    assert group_actions[0].meta["scope"] == "hostgroup"


def test_template_group_uses_templategroup_scope_on_zabbix_6_2_plus():
    from tests.conftest import FakeZabbixApi
    fake = FakeZabbixApi(version="7.0.0")
    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups="Templates",
        macros_json=None, tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake))

    group_actions = [a for a in plan.actions if a.kind == "hostgroup" and a.name == "Templates"]
    assert len(group_actions) == 1
    assert group_actions[0].meta["scope"] == "templategroup"


# --- フェーズ⑤差し戻し（1回目）回帰テスト -------------------------------------------------


def test_new_host_referencing_new_template_ordered_after_template(fake_zabbix):
    """指摘1: 新規テンプレートを参照する新規ホストは、テンプレートより後に作成される
    （SPEC §4-4 適用順序: hostgroup→template→item→trigger→host→webscenario）。"""
    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tpl Test ZbxExcel", visible_name=None,
        groups=None, macros_json=None, tags_json=None, description=None,
    ))
    cfg.hosts.append(_host_row(
        groups="Linux servers", templates="Tpl Test ZbxExcel",
        interface_type="agent", ip="10.0.0.1", use_ip="TRUE", status="enabled",
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    order = [(a.kind, a.name) for a in plan.actions]
    template_idx = order.index(("template", "Tpl Test ZbxExcel"))
    host_idx = order.index(("host", "web01"))
    assert template_idx < host_idx


def test_new_host_with_new_template_applies_end_to_end(fake_zabbix):
    """指摘1の実機シナリオ再現: 新規テンプレート+それを参照する新規ホスト+Webシナリオが
    1回のapplyで全件成功する（修正前はhostが先に実行され連鎖失敗していた）。"""
    from zbxexcel.applier import apply_plan

    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tpl Test ZbxExcel", visible_name=None,
        groups=None, macros_json=None, tags_json=None, description=None,
    ))
    cfg.hosts.append(_host_row(
        groups="Linux servers", templates="Tpl Test ZbxExcel",
        interface_type="agent", ip="10.0.0.1", use_ip="TRUE", status="enabled",
    ))
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check", delay="60",
        agent=None, retries="1", tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="top", url="http://example.com", status_codes="200",
        required_string=None, timeout="15", posts=None, follow_redirects="TRUE",
    ))
    api = _api(fake_zabbix)

    result = apply_plan(build_plan(cfg, api), api)

    assert result.failed == []
    assert any(o.get("host") == "web01" for o in fake_zabbix.store["host"].values())
    assert any(o.get("name") == "Homepage check" for o in fake_zabbix.store["httptest"].values())


def test_delete_order_is_reverse_of_create_order(fake_zabbix):
    """指摘1: delete は create/update の逆順（host→template→hostgroup）。"""
    fake_zabbix.seed("hostgroup", {"groupid": "1", "name": "G1"})
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.hostgroups.append(HostGroup(row=2, operation="delete", name="G1"))
    cfg.templates.append(Template(
        row=2, operation="delete", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description=None,
    ))
    cfg.hosts.append(_host_row(operation="delete", host="web01"))

    plan = build_plan(cfg, _api(fake_zabbix))

    kinds = [a.kind for a in plan.actions]
    assert kinds.index("host") < kinds.index("template") < kinds.index("hostgroup")


def test_second_diff_after_trigger_apply_shows_no_changes(fake_zabbix):
    """指摘2+3: apply後の再diffでトリガーが再createにならない（trigger.getの
    selectHosts + expandExpression。FakeはexpandExpression無しでは縮約形 {id}=0 を
    返す実機模擬なので、このテストは両パラメータ無しでは通らない）。"""
    from zbxexcel.applier import apply_plan

    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tpl Test ZbxExcel", visible_name=None,
        groups=None, macros_json=None, tags_json=None, description=None,
    ))
    cfg.triggers.append(Trigger(
        row=2, operation="", template_name="Tpl Test ZbxExcel", trigger_name="Ping lost",
        expression="last(/Tpl Test ZbxExcel/agent.ping)=0", priority="3",
        recovery_expression=None, manual_close=None, dependencies_json=None,
        tags_json=None, description=None,
    ))
    api = _api(fake_zabbix)

    result = apply_plan(build_plan(cfg, api), api)
    assert result.failed == []

    plan2 = build_plan(cfg, api)
    assert plan2.actions == []


def test_second_diff_after_webscenario_apply_shows_no_changes(fake_zabbix):
    """指摘4: apply後の再diffでWebシナリオが再createにならない（httptest.getの
    selectHostsと所有者解決の修正）。"""
    from zbxexcel.applier import apply_plan

    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check", delay="60",
        agent=None, retries="1", tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="top", url="http://example.com", status_codes="200",
        required_string=None, timeout="15", posts=None, follow_redirects="TRUE",
    ))
    api = _api(fake_zabbix)

    result = apply_plan(build_plan(cfg, api), api)
    assert result.failed == []

    plan2 = build_plan(cfg, api)
    assert plan2.actions == []


def test_websteps_blank_cells_omitted_from_payload(fake_zabbix):
    """指摘5: 空欄セルはstepsペイロードからキーごと省略され、follow_redirects/noは
    intで送られる（nullを送ると実機で 'a character string is expected' エラー）。"""
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [], "parentTemplates": [], "macros": [], "tags": [],
        "description": "",
    })
    cfg = DesiredConfig()
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check", delay="60",
        agent=None, retries=None, tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="top", url="http://example.com", status_codes=None,
        required_string=None, timeout=None, posts=None, follow_redirects="TRUE",
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    ws_actions = [a for a in plan.actions if a.kind == "webscenario"]
    assert len(ws_actions) == 1
    steps = ws_actions[0].meta["payload"]["steps"]
    assert steps == [{
        "no": 1, "name": "top", "url": "http://example.com", "follow_redirects": 1,
    }]
    assert isinstance(steps[0]["no"], int)
    assert isinstance(steps[0]["follow_redirects"], int)


def test_exporter_writes_expanded_trigger_expression(fake_zabbix, tmp_path):
    """指摘3（exporter側）: エクスポートされるトリガー式は縮約形 {7}=0 でなく展開形。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("trigger", {
        "triggerid": "7", "description": "High CPU",
        "expression": "last(/Tmpl1/cpu.load)>5",
        "hosts": [{"host": "Tmpl1"}], "priority": "3", "manual_close": "0",
        "recovery_expression": "", "tags": [], "dependencies": [], "comments": "",
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)

    cfg = load_workbook_config(export_path)
    assert len(cfg.triggers) == 1
    assert cfg.triggers[0].expression == "last(/Tmpl1/cpu.load)>5"


# --- フェーズ⑤差し戻し（2回目）回帰テスト -------------------------------------------------


def test_delete_rows_with_missing_parents_are_noop(fake_zabbix):
    """指摘12回帰: 親ごと削除済みの delete 行（Items/Triggers/WebScenarios）が残った
    ブックで build_plan がエラーなく actions 空を返す（SPEC §6: delete行は参照チェック免除）。"""
    cfg = DesiredConfig()
    cfg.items.append(Item(
        row=2, operation="delete", template_name="GoneTmpl", item_name=None, key="cpu.load",
        type=None, value_type=None, delay=None, units=None, history=None, trends=None,
        master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))
    cfg.triggers.append(Trigger(
        row=2, operation="delete", template_name="GoneTmpl", trigger_name="Ping lost",
        expression=None, priority=None, recovery_expression=None, manual_close=None,
        dependencies_json=None, tags_json=None, description=None,
    ))
    cfg.webscenarios.append(WebScenario(
        row=2, operation="delete", host_or_template="host-zbxexcel-01",
        name="Homepage check", delay=None, agent=None, retries=None, tags_json=None,
    ))

    plan = build_plan(cfg, _api(fake_zabbix))  # DiffErrorが送出されないこと

    assert plan.actions == []


def test_delete_rows_still_delete_when_target_exists(fake_zabbix):
    """指摘12回帰の対照: 対象が存在する delete 行は（親がExcelに無くても）削除される。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("item", {
        "itemid": "200", "hostid": "50", "key_": "cpu.load", "name": "CPU load",
        "type": "0", "value_type": "0", "tags": [],
    })
    cfg = DesiredConfig()
    cfg.items.append(Item(
        row=2, operation="delete", template_name="Tmpl1", item_name=None, key="cpu.load",
        type=None, value_type=None, delay=None, units=None, history=None, trends=None,
        master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert [(a.op, a.kind, a.name) for a in plan.actions] == [
        ("delete", "item", "Tmpl1:cpu.load"),
    ]


def test_exporter_resolves_master_key_and_skips_lld_generated(fake_zabbix, tmp_path):
    """指摘14回帰: exporter は master_itemid→master_key を解決し、flags=4（LLD自動生成）の
    アイテム・トリガーを書き出さない。エクスポート結果は validate も diff（変更なし）も通る。"""
    from zbxexcel.validator import validate

    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("item", {
        "itemid": "200", "hostid": "50", "key_": "master.key", "name": "Master item",
        "type": "0", "value_type": "0", "delay": "1m", "tags": [],
    })
    fake_zabbix.seed("item", {
        "itemid": "201", "hostid": "50", "key_": "dep.key", "name": "Dependent item",
        "type": "18", "value_type": "0", "master_itemid": "200", "tags": [],
    })
    fake_zabbix.seed("item", {
        "itemid": "202", "hostid": "50", "key_": "lld.generated[a]", "name": "LLD item",
        "type": "0", "value_type": "0", "flags": "4", "tags": [],
    })
    fake_zabbix.seed("trigger", {
        "triggerid": "7", "description": "Normal trigger",
        "expression": "last(/Tmpl1/master.key)>5", "hosts": [{"host": "Tmpl1"}],
        "priority": "3", "manual_close": "0", "recovery_expression": "",
        "tags": [], "dependencies": [], "comments": "",
    })
    fake_zabbix.seed("trigger", {
        "triggerid": "8", "description": "LLD trigger",
        "expression": "last(/Tmpl1/lld.generated[a])>5", "hosts": [{"host": "Tmpl1"}],
        "priority": "2", "manual_close": "0", "recovery_expression": "",
        "tags": [], "dependencies": [], "comments": "", "flags": "4",
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)
    cfg = load_workbook_config(export_path)

    assert sorted(i.key for i in cfg.items) == ["dep.key", "master.key"]  # LLD分は除外
    dep = next(i for i in cfg.items if i.key == "dep.key")
    assert dep.type == "dependent"
    assert dep.master_key == "master.key"  # master_itemidから解決済み
    assert [t.trigger_name for t in cfg.triggers] == ["Normal trigger"]  # LLD分は除外

    assert validate(cfg) == []  # dependent+master_key揃いでバリデーション通過
    assert build_plan(cfg, api).actions == []  # export→diff 往復で差分なし


# --- フェーズ⑤差し戻し（3回目・上位モデル直接修正）回帰テスト ------------------------------


def test_exporter_handles_binary_value_type(fake_zabbix, tmp_path):
    """指摘15回帰: value_type=binary(5, Zabbix 7.0+) のアイテムを export しても
    value_type が空欄にならず、validate を通過する。"""
    from zbxexcel.validator import validate

    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("item", {
        "itemid": "200", "hostid": "50", "key_": "browser.screenshot", "name": "Screenshot",
        "type": "22", "value_type": "5", "tags": [],
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)
    cfg = load_workbook_config(export_path)

    assert cfg.items[0].value_type == "binary"
    assert cfg.items[0].type == "browser"
    assert validate(cfg) == []


def test_exporter_skips_duplicate_trigger_names_with_warning(fake_zabbix, tmp_path, capsys):
    """指摘16回帰: 同一テンプレート内の同名トリガー（expression違い）は2つ目以降を
    export 対象外にし、stderr に警告を出す（SPEC §4-2）。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    for triggerid, expr in (("7", "last(/Tmpl1/a.key)>5"), ("8", "last(/Tmpl1/b.key)>5")):
        fake_zabbix.seed("trigger", {
            "triggerid": triggerid, "description": "Same name",
            "expression": expr, "hosts": [{"host": "Tmpl1"}],
            "priority": "3", "manual_close": "0", "recovery_expression": "",
            "tags": [], "dependencies": [], "comments": "",
        })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)
    cfg = load_workbook_config(export_path)

    assert len(cfg.triggers) == 1  # 2つ目はスキップ
    assert cfg.triggers[0].expression == "last(/Tmpl1/a.key)>5"  # 最初の1つが残る
    err = capsys.readouterr().err
    assert "同名のトリガー" in err
    assert "Tmpl1: Same name" in err


def test_exporter_skips_host_owned_and_inherited_triggers(fake_zabbix, tmp_path):
    """指摘17回帰: 所有者がホストのトリガー（テンプレート継承分・ホスト直下定義）は
    export しない（SPEC §4-2）。エクスポート結果は diff の参照エラーにならない。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("hostgroup", {"groupid": "1", "name": "Linux servers"})
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [], "groups": [{"groupid": "1", "name": "Linux servers"}],
        "parentTemplates": [{"host": "Tmpl1"}], "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("trigger", {
        "triggerid": "7", "description": "Template trigger",
        "expression": "last(/Tmpl1/a.key)>5", "hosts": [{"host": "Tmpl1"}],
        "priority": "3", "manual_close": "0", "recovery_expression": "",
        "tags": [], "dependencies": [], "comments": "",
    })
    fake_zabbix.seed("trigger", {
        "triggerid": "8", "description": "Template trigger",
        "expression": "last(/web01/a.key)>5", "hosts": [{"host": "web01"}],
        "priority": "3", "manual_close": "0", "recovery_expression": "",
        "tags": [], "dependencies": [], "comments": "",
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)
    cfg = load_workbook_config(export_path)

    assert [(t.template_name, t.trigger_name) for t in cfg.triggers] == [
        ("Tmpl1", "Template trigger"),
    ]  # ホスト所有（継承分）は除外
    assert build_plan(cfg, api).actions == []  # 参照エラーにならず差分なし


def test_crlf_in_zabbix_text_does_not_produce_false_update(fake_zabbix):
    """指摘18回帰: Zabbix側の \\r\\n と Excel側の \\n の改行コード差だけでは
    更新差分を出さない（SPEC §6）。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "line1\r\nline2",
    })
    cfg = DesiredConfig()
    cfg.templates.append(Template(
        row=2, operation="", template_name="Tmpl1", visible_name=None, groups=None,
        macros_json=None, tags_json=None, description="line1\nline2",
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert plan.actions == []


def test_export_writes_lf_normalized_text(fake_zabbix, tmp_path):
    """指摘18回帰（export側）: \\r\\n を含むテキストは \\n に正規化して書き出され、
    読み戻し（往復）で文字が壊れない。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "line1\r\nline2",
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)
    cfg = load_workbook_config(export_path)

    assert cfg.templates[0].description == "line1\nline2"
    assert build_plan(cfg, api).actions == []


def test_leading_trailing_whitespace_does_not_produce_false_update(fake_zabbix):
    """指摘19回帰: Zabbix側の値が先頭改行・末尾空白を含んでいても、Excel読み込みの
    strip() 済みの値との比較で偽更新を出さない（SPEC §6）。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    fake_zabbix.seed("item", {
        "itemid": "200", "hostid": "50", "key_": "script.item", "name": "Script item",
        "type": "21", "value_type": "4", "params": "\r\nreturn 1;\r\n", "tags": [],
    })
    cfg = DesiredConfig()
    cfg.items.append(Item(
        row=2, operation="", template_name="Tmpl1", item_name=None, key="script.item",
        type=None, value_type=None, delay=None, units=None, history=None, trends=None,
        master_key=None, params="return 1;", timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert plan.actions == []


def test_duplicate_name_triggers_diff_uses_first_occurrence(fake_zabbix):
    """指摘20回帰: 同一テンプレート内の同名トリガーは diff の既存判定も最初の1件を使う
    （exportのスキップ規則と同じ側。往復で2つ目のexpressionとの偽差分を出さない）。"""
    fake_zabbix.seed("template", {
        "templateid": "50", "host": "Tmpl1", "name": "Tmpl1", "groups": [],
        "macros": [], "tags": [], "description": "",
    })
    for triggerid, expr in (("7", "last(/Tmpl1/a.key)>5"), ("8", "last(/Tmpl1/b.key)>5")):
        fake_zabbix.seed("trigger", {
            "triggerid": triggerid, "description": "Same name",
            "expression": expr, "hosts": [{"host": "Tmpl1"}],
            "priority": "3", "manual_close": "0", "recovery_expression": "",
            "tags": [], "dependencies": [], "comments": "",
        })
    cfg = DesiredConfig()
    cfg.triggers.append(Trigger(
        row=2, operation="", template_name="Tmpl1", trigger_name="Same name",
        expression="last(/Tmpl1/a.key)>5", priority=None, recovery_expression=None,
        manual_close=None, dependencies_json=None, tags_json=None, description=None,
    ))

    plan = build_plan(cfg, _api(fake_zabbix))

    assert plan.actions == []  # 最初の1件と一致するので差分なし


def test_export_then_diff_shows_no_changes(fake_zabbix, tmp_path):
    fake_zabbix.seed("hostgroup", {"groupid": "1", "name": "Linux servers"})
    fake_zabbix.seed("host", {
        "hostid": "100", "host": "web01", "name": "web01", "status": "0",
        "interfaces": [{"interfaceid": "1", "type": "1", "ip": "10.0.0.1", "dns": "",
                         "port": "10050", "useip": "1", "main": "1"}],
        "groups": [{"groupid": "1", "name": "Linux servers"}],
        "parentTemplates": [], "macros": [], "tags": [], "description": "",
    })
    api = _api(fake_zabbix)

    export_path = tmp_path / "exported.xlsx"
    export_to_excel(api, export_path, host_filter=None)

    cfg = load_workbook_config(export_path)
    plan = build_plan(cfg, api)

    assert plan.actions == []
