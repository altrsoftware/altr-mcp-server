"""Tests for Pydantic input validation models."""
import pytest
from pydantic import ValidationError

from altr_mcp.models import (
    MaskingRule,
    validate_masking_rules,
    SidecarBinding,
    validate_access_rate_thresholds,
    validate_time_window_thresholds,
)


def test_masking_rule_valid():
    rule = MaskingRule(
        masking_policy=10001,
        role="ANALYST",
        tag_value="PII_SSN")
    assert rule.masking_policy == 10001


def test_masking_rule_out_of_range():
    with pytest.raises(ValidationError):
        MaskingRule(masking_policy=999, role="ANALYST", tag_value="PII_SSN")


def test_masking_rule_missing_role():
    with pytest.raises(ValidationError):
        MaskingRule(masking_policy=10001, tag_value="PII_SSN")


def test_validate_masking_rules_valid():
    result = validate_masking_rules(
        [{"masking_policy": 10001, "role": "A", "tag_value": "B"}])
    assert result is None


def test_validate_masking_rules_invalid():
    result = validate_masking_rules([{"masking_policy": "bad"}])
    assert result is not None
    assert "rules[0]" in result


def test_validate_masking_rules_empty():
    result = validate_masking_rules([])
    assert result == "No rules provided"


def test_sidecar_binding_valid():
    b = SidecarBinding(port=5432, repo_name="myrepo")
    assert b.port == 5432


def test_sidecar_binding_invalid_port():
    with pytest.raises(ValidationError):
        SidecarBinding(port=0, repo_name="myrepo")


def test_existing_access_rate_threshold():
    result = validate_access_rate_thresholds(
        [{"access_rate_unit": "hour", "access_rate_limit": 100, "action": "ALERT"}])
    assert result is None


def test_existing_time_window_threshold():
    result = validate_time_window_thresholds([{
        "day": ["monday"], "start_time": {"hour": 9, "minute": 0},
        "end_time": {"hour": 17, "minute": 0}, "timezone": "UTC", "action": "ALERT"
    }])
    assert result is None


@pytest.mark.parametrize("item, message", [
    ({"access_rate_unit": "HOUR", "access_rate_limit": 1, "action": "ALERT"},
     "access_rate_unit"),
    ({"access_rate_unit": "hour", "access_rate_limit": 0, "action": "ALERT"},
     "access_rate_limit"),
    ({"access_rate_unit": "hour", "access_rate_limit": 1, "action": "alert"},
     "action"),
    ({"access_rate_unit": "hour", "access_rate_limit": 1, "action": "ALERT",
      "extra": 1}, "extra"),
])
def test_access_rate_threshold_matches_the_api(item, message):
    """The API takes lowercase units and uppercase actions, exactly."""
    assert message in validate_access_rate_thresholds([item])


WINDOW = {"day": ["monday"], "start_time": {"hour": 9, "minute": 0},
          "end_time": {"hour": 17, "minute": 0}, "timezone": "UTC",
          "action": "BLOCK"}


@pytest.mark.parametrize("change, message", [
    ({"day": ["MONDAY"]}, "day.0"),
    ({"day": []}, "day"),
    ({"start_time": {"hour": 24, "minute": 0}}, "start_time.hour"),
    ({"end_time": {"hour": 0, "minute": 60}}, "end_time.minute"),
    ({"timezone": "Not/AZone"}, "timezone"),
])
def test_time_window_threshold_matches_the_api(change, message):
    assert message in validate_time_window_thresholds([{**WINDOW, **change}])


def test_rule_takes_all_values_instead_of_a_tag_value():
    assert validate_masking_rules(
        [{"masking_policy": 10001, "role": "A", "all_values": True}]) is None


@pytest.mark.parametrize("rule", [
    {"masking_policy": 10001, "role": "A"},
    {"masking_policy": 10001, "role": "A", "tag_value": "x", "all_values": True},
])
def test_rule_needs_exactly_one_of_tag_value_and_all_values(rule):
    assert "rules[0]: " in validate_masking_rules([rule])


def test_rule_refuses_unknown_keys_and_non_lists():
    assert "tag_value_regex" in validate_masking_rules(
        [{"masking_policy": 10001, "role": "A", "tag_value_regex": "*"}])
    assert validate_masking_rules({"role": "A"}) == (
        "rules must be a list of rule objects")


def test_time_range_refuses_unknown_keys():
    assert "start_time.second" in validate_time_window_thresholds(
        [{**WINDOW, "start_time": {"hour": 9, "minute": 0, "second": 30}}])


def test_any_timezone_passes_without_system_zone_data(monkeypatch):
    """Windows without tzdata has no zone list; the API then decides."""
    from altr_mcp import models
    monkeypatch.setattr(models, "_zones", lambda: frozenset())
    assert validate_time_window_thresholds([{**WINDOW, "timezone": "Europe/Paris"}]) is None
