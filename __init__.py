"""SP108E WS2815 integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_NAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN
from .pyledshop import WifiLedShopLight

PLATFORMS = [Platform.LIGHT]
type SP108EConfigEntry = ConfigEntry[WifiLedShopLight]


async def async_setup_entry(hass: HomeAssistant, entry: SP108EConfigEntry) -> bool:
    """Set up a controller and its light."""
    config = {**entry.data, **entry.options}
    try:
        entry.runtime_data = await hass.async_add_executor_job(
            WifiLedShopLight, entry.data[CONF_HOST], entry.data[CONF_NAME], config
        )
    except OSError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"host": entry.data[CONF_HOST]},
        ) from err

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SP108EConfigEntry) -> bool:
    """Unload the light platform."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
