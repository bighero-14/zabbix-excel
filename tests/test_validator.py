"""validator.py: 入力不正の全件検知テスト（SPEC §5・§9異常系）。"""

from __future__ import annotations

from zbxexcel.model import DesiredConfig, Host, HostGroup, Item, Trigger, WebScenario, WebStep
from zbxexcel.validator import validate


def _host(**kwargs) -> Host:
    base = dict(
        row=2, operation="", host="h1", visible_name=None, groups="g1", templates=None,
        interface_type="agent", ip="10.0.0.1", dns=None, port="10050", use_ip="TRUE",
        status="enabled", macros_json=None, tags_json=None, description=None,
    )
    base.update(kwargs)
    return Host(**base)


def _item(**kwargs) -> Item:
    base = dict(
        row=2, operation="", template_name="Tmpl1", item_name="CPU load", key="cpu.load",
        type="zabbix_agent", value_type="float", delay="1m", units=None, history=None,
        trends=None, master_key=None, params=None, timeout=None, preprocessing_json=None,
        tags_json=None, description=None,
    )
    base.update(kwargs)
    return Item(**base)


def test_valid_config_has_no_errors():
    cfg = DesiredConfig()
    cfg.hosts.append(_host())
    errors = validate(cfg)
    assert errors == []


def test_operation_invalid_value():
    cfg = DesiredConfig()
    cfg.hostgroups.append(HostGroup(row=2, operation="destroy", name="g1"))
    errors = validate(cfg)
    assert any("operation" in str(e) for e in errors)


def test_required_field_blank():
    cfg = DesiredConfig()
    cfg.hostgroups.append(HostGroup(row=2, operation="", name=None))
    errors = validate(cfg)
    assert any(e.column == "name" for e in errors)


def test_duplicate_key_detected():
    cfg = DesiredConfig()
    cfg.hostgroups.append(HostGroup(row=2, operation="", name="dup"))
    cfg.hostgroups.append(HostGroup(row=3, operation="", name="dup"))
    errors = validate(cfg)
    assert any("重複" in str(e) for e in errors)


def test_enum_outside_value_interface_type():
    cfg = DesiredConfig()
    cfg.hosts.append(_host(interface_type="bogus"))
    errors = validate(cfg)
    assert any(e.column == "interface_type" for e in errors)


def test_enum_outside_value_item_type():
    cfg = DesiredConfig()
    cfg.items.append(_item(type="not_a_type"))
    errors = validate(cfg)
    assert any(e.column == "type" for e in errors)


def test_master_key_missing_for_dependent_item():
    cfg = DesiredConfig()
    cfg.items.append(_item(type="dependent", master_key=None))
    errors = validate(cfg)
    assert any(e.column == "master_key" for e in errors)


def test_master_key_not_found():
    cfg = DesiredConfig()
    cfg.items.append(_item(type="dependent", master_key="does.not.exist"))
    errors = validate(cfg)
    assert any(e.column == "master_key" for e in errors)


def test_master_key_found_ok():
    cfg = DesiredConfig()
    cfg.items.append(_item(key="master.item", type="zabbix_agent"))
    cfg.items.append(_item(row=3, key="dep.item", type="dependent", master_key="master.item"))
    errors = validate(cfg)
    assert errors == []


def test_json_field_parse_error():
    cfg = DesiredConfig()
    cfg.hosts.append(_host(tags_json="{not valid json"))
    errors = validate(cfg)
    assert any(e.column == "tags_json" for e in errors)


def test_websteps_parent_scenario_missing():
    cfg = DesiredConfig()
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="step1", url="http://example.com", status_codes="200",
        required_string=None, timeout="10", posts=None, follow_redirects="TRUE",
    ))
    errors = validate(cfg)
    assert any("親シナリオ" in str(e) for e in errors)


def test_websteps_parent_scenario_found_ok():
    cfg = DesiredConfig()
    cfg.webscenarios.append(WebScenario(
        row=2, operation="", host_or_template="web01", name="Homepage check",
        delay="60", agent=None, retries="1", tags_json=None,
    ))
    cfg.websteps.append(WebStep(
        row=2, host_or_template="web01", scenario_name="Homepage check", no="1",
        step_name="step1", url="http://example.com", status_codes="200",
        required_string=None, timeout="10", posts=None, follow_redirects="TRUE",
    ))
    errors = validate(cfg)
    assert errors == []


def test_delete_row_only_requires_key_columns():
    cfg = DesiredConfig()
    cfg.hosts.append(Host(
        row=2, operation="delete", host="web01", visible_name=None, groups=None,
        templates=None, interface_type=None, ip=None, dns=None, port=None, use_ip=None,
        status=None, macros_json=None, tags_json=None, description=None,
    ))
    errors = validate(cfg)
    assert errors == []


def test_skip_row_ignores_bad_data():
    cfg = DesiredConfig()
    cfg.hosts.append(_host(operation="skip", interface_type="totally_bogus"))
    errors = validate(cfg)
    assert errors == []


def test_all_errors_collected_not_just_first():
    cfg = DesiredConfig()
    cfg.hostgroups.append(HostGroup(row=2, operation="", name=None))
    cfg.hosts.append(_host(interface_type="bogus"))
    errors = validate(cfg)
    assert len(errors) >= 2


# --- フェーズ⑤差し戻し（2回目）回帰テスト -------------------------------------------------


def test_item_type_map_covers_all_zabbix_item_types():
    """指摘13回帰: ITEM_TYPE_MAP が改訂SPEC §4-2 の全18タイプ（数値ID含め）と一致する。"""
    from zbxexcel.model import ITEM_TYPE_MAP, ITEM_TYPE_NAMES

    expected = {
        "zabbix_agent": 0, "trap": 2, "simple": 3, "internal": 5,
        "zabbix_agent_active": 7, "external": 10, "odbc": 11, "ipmi": 12,
        "ssh": 13, "telnet": 14, "calculated": 15, "jmx": 16, "snmp_trap": 17,
        "dependent": 18, "http_agent": 19, "snmp_agent": 20, "script": 21,
        "browser": 22,
    }
    assert ITEM_TYPE_MAP == expected
    assert ITEM_TYPE_NAMES == {v: k for k, v in expected.items()}


def test_new_item_types_pass_validation():
    """指摘13回帰: 追加7タイプ（odbc/ipmi/ssh/telnet/jmx/snmp_trap/browser）の
    アイテム行がバリデーションを通過する。"""
    cfg = DesiredConfig()
    for row, type_name in enumerate(
        ("odbc", "ipmi", "ssh", "telnet", "jmx", "snmp_trap", "browser"), start=2
    ):
        cfg.items.append(_item(row=row, key=f"{type_name}.key", type=type_name))
    errors = validate(cfg)
    assert errors == []
