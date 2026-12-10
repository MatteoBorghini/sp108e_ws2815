"""Options for the SP108E integration."""

from typing import Any

import probatio as vol

from homeassistant.config_entries import ConfigFlowResult, OptionsFlowWithReload

from .const import (
    CONF_EFFECT_NAME,
    CONF_EFFECT_SPEED,
    CONF_LEDS_PER_SEGMENT,
    CONF_SEGMENTS,
    DEFAULT_EFFECT_NAME,
    DEFAULT_EFFECT_SPEED,
    DEFAULT_LEDS_PER_SEGMENT,
    DEFAULT_SEGMENTS,
)
from .pyledshop.effects import MONO_EFFECTS, PRESET_EFFECTS

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SEGMENTS, default=DEFAULT_SEGMENTS): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=100)
        ),
        vol.Required(CONF_LEDS_PER_SEGMENT, default=DEFAULT_LEDS_PER_SEGMENT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=1024)
        ),
        vol.Required(CONF_EFFECT_NAME, default=DEFAULT_EFFECT_NAME): vol.In(
            list(MONO_EFFECTS) + list(PRESET_EFFECTS)
        ),
        vol.Required(CONF_EFFECT_SPEED, default=DEFAULT_EFFECT_SPEED): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=255)
        ),
    }
)


class OptionsFlowHandler(OptionsFlowWithReload):
    """Manage settings and reload the controller when they change."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage controller settings."""
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, {**self.config_entry.data, **self.config_entry.options}
            ),
        )
