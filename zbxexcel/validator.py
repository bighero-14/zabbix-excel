"""読み込んだ定義の検証（SPEC §5の入力不正を全て検知）。

全件収集して返す（最初の1件で止めない）。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Optional

from zbxexcel.model import (
    DesiredConfig,
    ModelValueError,
    host_status_to_id,
    interface_type_to_id,
    item_type_to_id,
    parse_json_field,
    parse_operation,
    priority_to_int,
    to_bool,
    to_int,
    value_type_to_id,
)


@dataclass
class ValidationError:
    sheet: str
    row: Optional[int]
    column: Optional[str]
    message: str

    def __str__(self) -> str:
        loc = self.sheet
        if self.row is not None:
            loc += f" 行{self.row}"
        if self.column is not None:
            loc += f" 列{self.column}"
        return f"{loc}: {self.message}"


def _op(errors: list[ValidationError], sheet: str, row_no: int, raw_op) -> Optional[str]:
    try:
        return parse_operation(raw_op)
    except ModelValueError as e:
        errors.append(ValidationError(sheet, row_no, "operation", str(e)))
        return None


def _check_required(errors, sheet, row_no, field_name, value):
    if value is None:
        errors.append(
            ValidationError(sheet, row_no, field_name, f"{field_name} は必須です（空欄不可）")
        )


def _check(errors, sheet, row_no, field_name, fn, value):
    try:
        return fn(value, field_name)
    except ModelValueError as e:
        errors.append(ValidationError(sheet, row_no, field_name, str(e)))
        return None


def validate(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []

    errors.extend(_validate_hostgroups(cfg))
    errors.extend(_validate_hosts(cfg))
    errors.extend(_validate_templates(cfg))
    errors.extend(_validate_items(cfg))
    errors.extend(_validate_triggers(cfg))
    errors.extend(_validate_webscenarios(cfg))
    errors.extend(_validate_websteps(cfg))

    return errors


def _validate_hostgroups(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[str, int] = {}
    for hg in cfg.hostgroups:
        op = _op(errors, "HostGroups", hg.row, hg.operation)
        if op == "skip":
            continue
        _check_required(errors, "HostGroups", hg.row, "name", hg.name)
        if hg.name is not None:
            if hg.name in seen:
                errors.append(ValidationError(
                    "HostGroups", hg.row, "name",
                    f"name '{hg.name}' が行{seen[hg.name]}と重複しています",
                ))
            else:
                seen[hg.name] = hg.row
    return errors


def _validate_hosts(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[str, int] = {}
    for h in cfg.hosts:
        op = _op(errors, "Hosts", h.row, h.operation)
        if op == "skip":
            continue
        _check_required(errors, "Hosts", h.row, "host", h.host)
        if h.host is not None:
            if h.host in seen:
                errors.append(ValidationError(
                    "Hosts", h.row, "host",
                    f"host '{h.host}' が行{seen[h.host]}と重複しています",
                ))
            else:
                seen[h.host] = h.row

        if op == "delete":
            continue  # delete行はキー以外の列を要求しない

        _check_required(errors, "Hosts", h.row, "groups", h.groups)
        _check_required(errors, "Hosts", h.row, "interface_type", h.interface_type)
        _check(errors, "Hosts", h.row, "interface_type", interface_type_to_id, h.interface_type)
        _check_required(errors, "Hosts", h.row, "status", h.status)
        _check(errors, "Hosts", h.row, "status", host_status_to_id, h.status)
        _check(errors, "Hosts", h.row, "use_ip", to_bool, h.use_ip)
        _check(errors, "Hosts", h.row, "macros_json", parse_json_field, h.macros_json)
        _check(errors, "Hosts", h.row, "tags_json", parse_json_field, h.tags_json)
    return errors


def _validate_templates(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[str, int] = {}
    for t in cfg.templates:
        op = _op(errors, "Templates", t.row, t.operation)
        if op == "skip":
            continue
        _check_required(errors, "Templates", t.row, "template_name", t.template_name)
        if t.template_name is not None:
            if t.template_name in seen:
                errors.append(ValidationError(
                    "Templates", t.row, "template_name",
                    f"template_name '{t.template_name}' が行{seen[t.template_name]}と重複しています",
                ))
            else:
                seen[t.template_name] = t.row

        if op == "delete":
            continue

        _check(errors, "Templates", t.row, "macros_json", parse_json_field, t.macros_json)
        _check(errors, "Templates", t.row, "tags_json", parse_json_field, t.tags_json)
    return errors


def _validate_items(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[tuple, int] = {}
    by_template: dict[str, list] = defaultdict(list)
    for i in cfg.items:
        if i.template_name is not None:
            by_template[i.template_name].append(i)

    for i in cfg.items:
        op = _op(errors, "Items", i.row, i.operation)
        if op == "skip":
            continue
        _check_required(errors, "Items", i.row, "template_name", i.template_name)
        _check_required(errors, "Items", i.row, "key", i.key)

        if i.template_name is not None and i.key is not None:
            k = (i.template_name, i.key)
            if k in seen:
                errors.append(ValidationError(
                    "Items", i.row, "key",
                    f"(template_name,key) {k} が行{seen[k]}と重複しています",
                ))
            else:
                seen[k] = i.row

        if op == "delete":
            continue

        _check_required(errors, "Items", i.row, "item_name", i.item_name)
        _check_required(errors, "Items", i.row, "type", i.type)
        item_type = _check(errors, "Items", i.row, "type", item_type_to_id, i.type)
        _check_required(errors, "Items", i.row, "value_type", i.value_type)
        _check(errors, "Items", i.row, "value_type", value_type_to_id, i.value_type)
        _check(errors, "Items", i.row, "preprocessing_json", parse_json_field, i.preprocessing_json)
        _check(errors, "Items", i.row, "tags_json", parse_json_field, i.tags_json)

        if item_type is not None and i.type == "dependent":
            if i.master_key is None:
                errors.append(ValidationError(
                    "Items", i.row, "master_key", "type=dependent の場合 master_key は必須です",
                ))
            elif i.template_name is not None:
                candidates = [
                    other for other in by_template[i.template_name]
                    if other is not i and other.key == i.master_key
                ]
                if not candidates:
                    errors.append(ValidationError(
                        "Items", i.row, "master_key",
                        f"master_key '{i.master_key}' が同一template_name '{i.template_name}' 内に見つかりません",
                    ))
    return errors


def _validate_triggers(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[tuple, int] = {}
    for t in cfg.triggers:
        op = _op(errors, "Triggers", t.row, t.operation)
        if op == "skip":
            continue
        _check_required(errors, "Triggers", t.row, "template_name", t.template_name)
        _check_required(errors, "Triggers", t.row, "trigger_name", t.trigger_name)

        if t.template_name is not None and t.trigger_name is not None:
            k = (t.template_name, t.trigger_name)
            if k in seen:
                errors.append(ValidationError(
                    "Triggers", t.row, "trigger_name",
                    f"(template_name,trigger_name) {k} が行{seen[k]}と重複しています",
                ))
            else:
                seen[k] = t.row

        if op == "delete":
            continue

        _check_required(errors, "Triggers", t.row, "expression", t.expression)
        _check_required(errors, "Triggers", t.row, "priority", t.priority)
        _check(errors, "Triggers", t.row, "priority", priority_to_int, t.priority)
        _check(errors, "Triggers", t.row, "manual_close", to_bool, t.manual_close)
        _check(errors, "Triggers", t.row, "dependencies_json", parse_json_field, t.dependencies_json)
        _check(errors, "Triggers", t.row, "tags_json", parse_json_field, t.tags_json)
    return errors


def _validate_webscenarios(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[tuple, int] = {}
    for w in cfg.webscenarios:
        op = _op(errors, "WebScenarios", w.row, w.operation)
        if op == "skip":
            continue
        _check_required(errors, "WebScenarios", w.row, "host_or_template", w.host_or_template)
        _check_required(errors, "WebScenarios", w.row, "name", w.name)

        if w.host_or_template is not None and w.name is not None:
            k = (w.host_or_template, w.name)
            if k in seen:
                errors.append(ValidationError(
                    "WebScenarios", w.row, "name",
                    f"(host_or_template,name) {k} が行{seen[k]}と重複しています",
                ))
            else:
                seen[k] = w.row

        if op == "delete":
            continue

        _check(errors, "WebScenarios", w.row, "tags_json", parse_json_field, w.tags_json)
    return errors


def _validate_websteps(cfg: DesiredConfig) -> list[ValidationError]:
    errors: list[ValidationError] = []
    seen: dict[tuple, int] = {}

    scenario_keys = {
        (w.host_or_template, w.name)
        for w in cfg.webscenarios
        if w.host_or_template is not None and w.name is not None
    }

    for s in cfg.websteps:
        _check_required(errors, "WebSteps", s.row, "host_or_template", s.host_or_template)
        _check_required(errors, "WebSteps", s.row, "scenario_name", s.scenario_name)
        _check_required(errors, "WebSteps", s.row, "no", s.no)
        _check_required(errors, "WebSteps", s.row, "step_name", s.step_name)
        _check_required(errors, "WebSteps", s.row, "url", s.url)
        _check(errors, "WebSteps", s.row, "no", to_int, s.no)
        _check(errors, "WebSteps", s.row, "follow_redirects", to_bool, s.follow_redirects)

        if s.host_or_template is not None and s.scenario_name is not None:
            parent = (s.host_or_template, s.scenario_name)
            if parent not in scenario_keys:
                errors.append(ValidationError(
                    "WebSteps", s.row, "scenario_name",
                    f"親シナリオ (host_or_template,name)={parent} が WebScenarios に見つかりません",
                ))

        if s.host_or_template is not None and s.scenario_name is not None and s.no is not None:
            k = (s.host_or_template, s.scenario_name, s.no)
            if k in seen:
                errors.append(ValidationError(
                    "WebSteps", s.row, "no",
                    f"(host_or_template,scenario_name,no) {k} が行{seen[k]}と重複しています",
                ))
            else:
                seen[k] = s.row
    return errors
