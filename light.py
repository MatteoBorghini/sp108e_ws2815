import logging
from typing import Any

# HA imports
from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.util.color import color_temperature_to_rgb

# Internal imports
from . import SP108EConfigEntry
from .pyledshop import WifiLedShopLight
from .const import DOMAIN, SOLID_EFFECT_NAME

_LOGGER = logging.getLogger(__name__)
PARALLEL_UPDATES = 1

async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: SP108EConfigEntry,
    async_add_entities: AddEntitiesCallback
) -> None:
    """Set up SP108E WS2815 light from a config entry."""
    async_add_entities([SP108ELight(config_entry.runtime_data, config_entry)])
    
class SP108ELight(LightEntity):
    """Modern implementation of SP108E light"""

    _attr_has_entity_name = True
    _attr_icon = "mdi:led-strip-variant"
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}
    _attr_color_mode = ColorMode.RGB
    _attr_min_color_temp_kelvin = 2000
    _attr_max_color_temp_kelvin = 6535
    _attr_supported_features = LightEntityFeature.EFFECT

    def __init__(self, driver: WifiLedShopLight, entry: SP108EConfigEntry) -> None:
        # Initialize the light
        self._driver = driver
        self._entry = entry
        self._temperature_rgb: tuple[int, int, int] | None = None

        # Light's Unique ID based on entry_id
        self._attr_unique_id = entry.entry_id
        self._attr_name = None

        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.data[CONF_NAME],
            manufacturer="SP108E",
            model="SP108E Wi-Fi",
            configuration_url=f"http://{entry.data[CONF_HOST]}",
        )
    
    @property
    def is_on(self) -> bool:
        """Return true if light is on."""
        return self._driver.is_on

    @property
    def brightness(self) -> int | None:
        """Return the brightness of this light between 0..255."""
        return self._driver.brightness

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return the RGB color value [int, int, int]."""
        return self._driver.rgb_color

    @property
    def effect_list(self) -> list[str] | None:
        """Return the list of supported effects."""
        return self._driver.effect_list

    @property
    def effect(self) -> str | None:
        """Return the current effect."""
        return self._driver.effect
    
    @property
    def icon(self) -> str:
        """Return the icon of the light based on state."""
        if self.is_on:
            return "mdi:led-strip-variant"
        return "mdi:led-strip-variant-off"

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on the light."""
        
        try:
            await self.hass.async_add_executor_job(self._driver.turn_on)
            if ATTR_BRIGHTNESS in kwargs:
                await self.hass.async_add_executor_job(
                    self._driver.set_brightness, kwargs[ATTR_BRIGHTNESS]
                )
            if ATTR_RGB_COLOR in kwargs:
                await self.hass.async_add_executor_job(
                    self._driver.set_rgb, kwargs[ATTR_RGB_COLOR]
                )
                self._set_rgb_mode()
            elif ATTR_COLOR_TEMP_KELVIN in kwargs:
                temperature = kwargs[ATTR_COLOR_TEMP_KELVIN]
                red, green, blue = color_temperature_to_rgb(temperature)
                rgb = (round(red), round(green), round(blue))
                await self.hass.async_add_executor_job(self._driver.set_rgb, rgb)
                self._temperature_rgb = rgb
                self._attr_color_temp_kelvin = temperature
                self._attr_color_mode = ColorMode.COLOR_TEMP
            if ATTR_EFFECT in kwargs:
                await self.hass.async_add_executor_job(
                    self._driver.set_effect, kwargs[ATTR_EFFECT]
                )
                self._set_rgb_mode()
        except OSError as err:
            self._set_available(False)
            self.async_write_ha_state()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"host": self._entry.data[CONF_HOST]},
            ) from err
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

        # Update the state in HA
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off the light."""
        try:
            await self.hass.async_add_executor_job(self._driver.turn_off)
        except OSError as err:
            self._set_available(False)
            self.async_write_ha_state()
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
                translation_placeholders={"host": self._entry.data[CONF_HOST]},
            ) from err
        self.async_write_ha_state()
    
    async def async_update(self) -> None:
        """Fetch new state data for this light via polling."""
        try:
            updated = await self.hass.async_add_executor_job(self._driver.sync_state)
        except OSError:
            self._set_available(False)
        else:
            if updated:
                self._set_available(True)
                if self._temperature_rgb is not None and (
                    self._driver.rgb_color != self._temperature_rgb
                    or self._driver.effect != SOLID_EFFECT_NAME
                ):
                    self._set_rgb_mode()

    def _set_rgb_mode(self) -> None:
        """Discard the emulated temperature when the color or effect changes."""
        self._temperature_rgb = None
        self._attr_color_temp_kelvin = None
        self._attr_color_mode = ColorMode.RGB

    def _set_available(self, available: bool) -> None:
        """Log availability transitions once."""
        if self.available != available:
            if available:
                _LOGGER.info("Controller %s is available again", self._entry.data[CONF_HOST])
            else:
                _LOGGER.warning("Controller %s is unavailable", self._entry.data[CONF_HOST])
        self._attr_available = available
