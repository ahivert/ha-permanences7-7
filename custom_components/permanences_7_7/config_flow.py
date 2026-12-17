"""Config flow: pick the centre to follow."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import CentreSummary, PermanencesClient, PermanencesError
from .const import CONF_CENTRE_ID, DOMAIN


def _option(centre: CentreSummary) -> SelectOptionDict:
    return SelectOptionDict(
        value=centre.id,
        label=f"{centre.name} ({centre.postal_code} {centre.city})",
    )


class PermanencesConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a centre."""

    VERSION = 1

    def __init__(self) -> None:
        self._centres: list[CentreSummary] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        client = PermanencesClient(async_get_clientsession(self.hass))
        errors: dict[str, str] = {}
        if not self._centres:
            try:
                self._centres = await client.list_centres()
            except PermanencesError:
                return self.async_abort(reason="cannot_connect")

        if user_input is not None:
            centre_id = user_input[CONF_CENTRE_ID]
            await self.async_set_unique_id(centre_id)
            self._abort_if_unique_id_configured()
            try:
                centre = await client.get_centre(centre_id)
            except PermanencesError:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"Centre médical {centre.name}",
                    data={CONF_CENTRE_ID: centre_id},
                )

        schema = probatio.Schema(
            {
                probatio.Required(CONF_CENTRE_ID): SelectSelector(
                    SelectSelectorConfig(
                        options=[_option(c) for c in self._centres],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)
