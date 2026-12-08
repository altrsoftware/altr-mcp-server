from functools import cache
from typing import Literal, Optional
from zoneinfo import available_timezones

from pydantic import (
    BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator)

ACTIONS = ("ALERT", "BLOCK")
ACCESS_RATE_UNITS = ("minute", "hour", "day", "week", "month")
DAYS = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


@cache
def _zones() -> frozenset[str]:
    return frozenset(available_timezones())


class TimeRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)


class AccessRateThreshold(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_rate_unit: Literal[ACCESS_RATE_UNITS]
    access_rate_limit: int = Field(gt=0)
    action: Literal[ACTIONS]


class TimeWindowThreshold(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: list[Literal[DAYS]] = Field(min_length=1)
    start_time: TimeRange
    end_time: TimeRange
    timezone: str
    action: Literal[ACTIONS]

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        # Empty without system zone data (Windows without tzdata): accept any.
        zones = _zones()
        if zones and value != "UTC" and value not in zones:
            raise ValueError("must be an IANA timezone such as America/New_York")
        return value


def validate_access_rate_thresholds(items: list[dict]) -> Optional[str]:
    """Validate a list of access rate threshold dicts.

    Returns None if all items are valid, or a newline-joined string of
    field-level error messages if any items are invalid.
    """
    if items is None:
        return None

    errors = []
    for i, item in enumerate(items):
        try:
            AccessRateThreshold.model_validate(item)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"])
                msg = err["msg"]
                errors.append(f"access_rate_thresholds[{i}].{loc}: {msg}")

    return "\n".join(errors) if errors else None


MASKING_LEVELS = range(10000, 10010)
# The API lists 10010 among supported masks, but it is the outcome of a policy
# that cannot apply a level, never a level a rule or default may choose.
POLICY_ERROR_AT_RUNTIME = 10010


class MaskingRule(BaseModel):
    """Single masking rule for create_policy and add_rules."""
    model_config = ConfigDict(extra="forbid")
    masking_policy: int = Field(
        ge=MASKING_LEVELS.start, le=MASKING_LEVELS.stop - 1)
    role: str = Field(min_length=1)
    tag_value: str | None = Field(default=None, min_length=1, max_length=256)
    all_values: bool = False
    access_rate_thresholds: list[AccessRateThreshold] = []
    time_window_thresholds: list[TimeWindowThreshold] = []

    @model_validator(mode="after")
    def _one_value(self):
        if (self.tag_value is None) == (not self.all_values):
            raise ValueError("give either tag_value or all_values=true, not both")
        return self


def validate_masking_rules(items: list[dict]) -> Optional[str]:
    """Validate a list of masking rule dicts.

    Returns None if valid, error string if invalid.
    """
    if not items:
        return "No rules provided"
    if not isinstance(items, list):
        return "rules must be a list of rule objects"
    errors = []
    for i, item in enumerate(items):
        try:
            MaskingRule.model_validate(item)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"])
                where = f"rules[{i}]" + (f".{loc}" if loc else "")
                errors.append(f"{where}: {err['msg']}")
    return "\n".join(errors) if errors else None


class SidecarBinding(BaseModel):
    """Sidecar listener binding parameters."""
    port: int = Field(gt=0, le=65535)
    repo_name: str


def validate_time_window_thresholds(items: list[dict]) -> Optional[str]:
    """Validate a list of time window threshold dicts.

    Returns None if all items are valid, or a newline-joined string of
    field-level error messages if any items are invalid.
    """
    if items is None:
        return None

    errors = []
    for i, item in enumerate(items):
        try:
            TimeWindowThreshold.model_validate(item)
        except ValidationError as exc:
            for err in exc.errors():
                loc = ".".join(str(p) for p in err["loc"])
                msg = err["msg"]
                errors.append(f"time_window_thresholds[{i}].{loc}: {msg}")

    return "\n".join(errors) if errors else None
