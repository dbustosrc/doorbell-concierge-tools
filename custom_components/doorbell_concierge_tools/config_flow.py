"""Choose the only conversation agent and To-Do list this API may use."""

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig, ObjectSelector

from .const import CONF_AGENT, CONF_TODO, CONF_PROFILES, CONF_VISION, CONTEXT_ENTITIES, DOMAIN, NAME
from .evidence import normalized_name


def validate_profiles(hass, profiles):
    """Validate a fixed alias-to-source map; tool callers cannot choose entities."""
    if not isinstance(profiles, list):
        return False
    aliases = set()
    domains = {"presence_record": "sensor", "person": "person", "phone_tracker": "device_tracker",
        "bermuda_area": "sensor", "bermuda_last_seen": "sensor"}
    for profile in profiles:
        if (not isinstance(profile, dict) or not isinstance(profile.get("aliases"), list)
                or not profile["aliases"] or set(profile) - {"aliases", "entrance_area", *domains}):
            return False
        for alias in profile["aliases"]:
            if not isinstance(alias, str) or not normalized_name(alias) or normalized_name(alias) in aliases:
                return False
            aliases.add(normalized_name(alias))
        for key, domain in domains.items():
            entity = profile.get(key)
            if entity and (not isinstance(entity, str) or entity.split(".")[0] != domain or hass.states.get(entity) is None):
                return False
        if "entrance_area" in profile and not isinstance(profile["entrance_area"], str):
            return False
    return True


class ConciergeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """A single tool set with one fixed destination and one authorized agent."""

    VERSION = 1

    def _schema(self, defaults):
        schema = {
            vol.Required(CONF_AGENT): EntitySelector(EntitySelectorConfig(domain="conversation")),
            vol.Required(CONF_TODO): EntitySelector(EntitySelectorConfig(domain="todo")),
            **{vol.Optional(key): EntitySelector(EntitySelectorConfig(domain=domain))
                for key, domain in CONTEXT_ENTITIES.items()},
            vol.Optional(CONF_VISION): EntitySelector(EntitySelectorConfig(domain="ai_task")),
            vol.Optional(CONF_PROFILES): ObjectSelector(),
        }
        return self.add_suggested_values_to_schema(vol.Schema(schema), defaults)

    def _validate(self, data):
        if not validate_profiles(self.hass, data.get(CONF_PROFILES, [])):
            return {"base": "invalid_profiles"}
        required = [CONF_AGENT, CONF_TODO, *CONTEXT_ENTITIES, CONF_VISION]
        if any(self.hass.states.get(data[key]) is None for key in required if data.get(key)):
            return {"base": "entity_unavailable"}
        todo = self.hass.states.get(data[CONF_TODO])
        if (int(todo.attributes.get("supported_features", 0)) & 69) != 69:
            return {"base": "unsupported_list"}
        return {}

    async def async_step_reconfigure(self, user_input=None):
        """Reconfigure selected sources using native entry update and reload."""
        entry = self._get_reconfigure_entry()
        errors = self._validate(user_input) if user_input is not None else {}
        if user_input is not None and not errors:
            return self.async_update_reload_and_abort(entry, data=user_input)
        return self.async_show_form(step_id="reconfigure", data_schema=self._schema(entry.data), errors=errors)

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Create the tool set; no entity exposure or provider settings change."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            errors = self._validate(user_input)
            if not errors:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=NAME, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self._schema(user_input or {}),
            errors=errors,
        )
