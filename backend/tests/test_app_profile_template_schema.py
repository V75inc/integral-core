import pytest

from app.schemas.agentive.app_profile_templates import parse_templates


@pytest.mark.parametrize(
    "extra",
    [
        {"published": True},
        {"audience": "hybrid"},
        {"service_principal_id": "operator"},
        {"revision": True},
        {"requested_capabilities": {"sample": ["*"]}},
        {"requested_capabilities": {"sample": ["one", "one"]}},
        {"requested_capabilities": {"sample": {"mode": "standing"}}},
    ],
)
def test_profile_templates_cannot_declare_authority(extra):
    template = {"key": "guide", "revision": 1, "audience": "staff", "name": "Guide"}
    with pytest.raises(ValueError):
        parse_templates([{**template, **extra}])


def test_profile_template_keys_are_stable_and_bounded():
    template = {"key": "guide", "revision": 1, "audience": "staff", "name": "Guide"}
    with pytest.raises(ValueError):
        parse_templates([template, template])
    with pytest.raises(ValueError):
        parse_templates([dict(template, key=f"guide_{i}") for i in range(17)])
