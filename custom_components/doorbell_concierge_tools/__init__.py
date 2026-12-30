"""Restricted LLM tools and admin-only native transcript finalization."""

import logging
from copy import deepcopy

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.helpers import config_validation as cv, llm
from homeassistant.helpers.service import async_register_admin_service

from .api import ConciergeAPI
from .const import DOMAIN, CONF_FRIGATE_ZONE, CONF_MESSAGE_LANGUAGE, CONF_PROFILES
from .settings import DEFAULT_OPTIONS

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Materialize the old API's fixed defaults once, preserving existing setups."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        # Versions 0.1–0.6 required this exact zone and used it for an omitted
        # profile area. It is a compatibility migration, never a new-setup or
        # runtime fallback. Subsequent reads use only the saved configuration.
        legacy_zone = "garage"
        data = deepcopy(dict(entry.data))
        for profile in data.get(CONF_PROFILES, []):
            if profile.get("bermuda_area") and not profile.get("entrance_area"):
                profile["entrance_area"] = legacy_zone
        options = {**DEFAULT_OPTIONS, CONF_FRIGATE_ZONE: legacy_zone,
            CONF_MESSAGE_LANGUAGE: "es", **entry.options}
        hass.config_entries.async_update_entry(entry, data=data, options=options, minor_version=2)
    return True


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
