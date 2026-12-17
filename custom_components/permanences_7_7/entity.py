"""Base entity: one device per centre."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MANUFACTURER
from .coordinator import PermanencesCoordinator


class PermanencesEntity(CoordinatorEntity[PermanencesCoordinator]):
    """Common device and naming for the integration's entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PermanencesCoordinator, key: str) -> None:
        super().__init__(coordinator)
        centre_id = coordinator.centre_id
        self._attr_unique_id = f"{centre_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, centre_id)},
            name=coordinator.config_entry.title,
            manufacturer=MANUFACTURER,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"https://permanences7-7.fr/centres/{centre_id}",
        )
