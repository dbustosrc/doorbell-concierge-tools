"""Restricted LLM tools and admin-only native transcript finalization."""

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import config_validation as cv, llm
from homeassistant.helpers.service import async_register_admin_service

from .api import ConciergeAPI
from .const import DOMAIN

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Register the API through Home Assistant's supported LLM extension point."""
    api = ConciergeAPI(hass, entry)
    entry.async_on_unload(llm.async_register_api(hass, api))

    async def finalize_turn(call):
        try:
            return await api.lifecycle.finalize_turn(call.data["conversation_id"], call)
        except Exception:
            _LOGGER.exception("Failed to finalize the saved native concierge transcript")
            raise

    async_register_admin_service(hass, DOMAIN, "finalize_turn", finalize_turn,
        schema=vol.Schema({vol.Required("conversation_id"): vol.All(str, vol.Length(min=1))}),
        supports_response=SupportsResponse.ONLY)
    entry.async_on_unload(lambda: hass.services.async_remove(DOMAIN, "finalize_turn"))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Home Assistant invokes the registered API cleanup callback on unload."""
    return True
