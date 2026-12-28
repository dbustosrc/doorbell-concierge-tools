"""Offer a restricted LLM API, without entities, scripts or device controls."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, llm

from .api import ConciergeAPI
from .const import DOMAIN

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the API through Home Assistant's supported LLM extension point."""
    entry.async_on_unload(llm.async_register_api(hass, ConciergeAPI(hass, entry)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Home Assistant invokes the registered API cleanup callback on unload."""
    return True
