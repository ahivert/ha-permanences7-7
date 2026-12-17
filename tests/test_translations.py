"""Translations and icons stay consistent."""

import json
from pathlib import Path
from typing import Any

import pytest

from custom_components.permanences_7_7 import sensor

COMPONENT = Path(__file__).parent.parent / "custom_components" / "permanences_7_7"


def load(relative: str) -> dict[str, Any]:
    return json.loads((COMPONENT / relative).read_text())


def flatten(data: dict[str, Any], prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for key, value in data.items():
        path = f"{prefix}{key}"
        if isinstance(value, dict):
            keys |= flatten(value, f"{path}.")
        else:
            keys.add(path)
    return keys


def test_translations_same_keys() -> None:
    assert flatten(load("translations/en.json")) == flatten(
        load("translations/fr.json")
    )


@pytest.mark.parametrize("language", ["en", "fr"])
def test_entity_translation_keys_exist(language: str) -> None:
    entities = load(f"translations/{language}.json")["entity"]
    for description in sensor.SENSORS:
        assert description.translation_key in entities["sensor"]
    assert "my_ticket" in entities["text"]


def test_icons_have_translations() -> None:
    en = load("translations/en.json")["entity"]
    icons = load("icons.json")["entity"]
    for platform, entities in icons.items():
        for key in entities:
            assert key in en[platform]
    sensors = {d.translation_key for d in sensor.SENSORS}
    assert sensors == set(icons["sensor"])
    assert set(icons["text"]) == {"my_ticket"}
