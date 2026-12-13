"""Host-resolved profile review limits. These values cannot issue App grants."""

from __future__ import annotations

import time
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.contracts.operations import canonical_request_hash

ExactId = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^\S+$")]


class CapabilityRule(BaseModel):
    """One exact App installation and host capability. No wildcard or inheritance."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    app_id: ExactId
    key: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,255}$")
    mode: Literal["off", "review", "standing"] = "off"
    within_skill: ExactId | None = None


class ProfileReviewPolicy(BaseModel):
    """Immutable server configuration resolved alongside the current grant.

    The host verifies management authority and loads the current revision.
    Never parse policy from visitor messages, model arguments or skill text.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)
    version: Literal[1]
    revision: int = Field(gt=0)
    workspace_id: ExactId
    service_principal_id: ExactId
    profile_key: ExactId
    profile_revision: ExactId
    audience: Literal["public", "staff"]
    contract_fingerprint: str = Field(pattern="^[0-9a-f]{64}$")
    expires_at: int = Field(gt=0, description="Exclusive Unix time in seconds")
    rules: tuple[CapabilityRule, ...] = Field(default=(), max_length=512)

    @field_validator("version", mode="before")
    @classmethod
    def exact_version(cls, value: int) -> int:
        """Reject implicit boolean and numeric coercions."""
        if type(value) is not int:
            raise ValueError("Expected an integer policy version")
        return value

    @model_validator(mode="after")
    def unique_keys(self) -> Self:
        """The trusted contract must use distinct host keys across installations."""
        if len({r.key for r in self.rules}) != len(self.rules):
            raise ValueError("Duplicate capability review rule")
        by_key = {rule.key: rule for rule in self.rules}
        for rule in self.rules:
            if rule.within_skill is not None:
                parent = by_key.get(rule.within_skill)
                if (
                    not parent
                    or parent.key == rule.key
                    or parent.app_id != rule.app_id
                    or parent.mode == "off"
                    or rule.mode == "off"
                    or (parent.mode == "standing" and rule.mode != "standing")
                ):
                    raise ValueError("Invalid skill restriction")
        return self

    def fingerprint(self) -> str:
        """Changing the review terms invalidates prior session bindings."""
        return canonical_request_hash(self.model_dump(mode="json"))

    def review_requirement(
        self,
        app_id: str,
        key: str,
        *,
        invocation: Literal["read", "direct", "staged"],
        mandatory_review: bool,
        reviewer_available: bool,
    ) -> Literal["blocked", "review", "no_additional_review"]:
        """Compute a review floor only. No outcome establishes permission.

        The command case is for authoring and review until an independent
        actor contract exists. The read host uses automatic_read_keys for bulk filtering.
        """
        rule = next(
            (item for item in self.rules if item.app_id == app_id and item.key == key),
            None,
        )
        if (
            self.expires_at <= time.time()
            or rule is None
            or rule.within_skill is not None
            or rule.mode == "off"
            or invocation not in ("read", "direct", "staged")
        ):
            return "blocked"
        if (
            rule.mode == "review"
            or invocation == "staged"
            or mandatory_review is not False
        ):
            return "review" if reviewer_available is True else "blocked"
        return "no_additional_review"

    def automatic_read_keys(self, declarations: dict[str, dict]) -> frozenset[str]:
        """Constrain an already typed read host. Review-only stays unavailable."""
        if self.expires_at <= time.time():
            return frozenset()
        return frozenset(
            rule.key
            for rule in self.rules
            if rule.mode == "standing"
            and declarations.get(rule.key, {}).get("app_id") == rule.app_id
        )
