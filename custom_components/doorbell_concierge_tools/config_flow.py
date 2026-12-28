"""Choose the only conversation agent and To-Do list this API may use."""

from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig

from .const import CONF_AGENT, CONF_TODO, CONTEXT_ENTITIES, DOMAIN, NAME


class ConciergeConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """A single tool set with one fixed destination and one authorized agent."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Create the tool set; no entity exposure or provider settings change."""
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            agent = self.hass.states.get(user_input[CONF_AGENT])
            todo = self.hass.states.get(user_input[CONF_TODO])
            if (agent is None or todo is None or any(
                self.hass.states.get(user_input[key]) is None
                for key in CONTEXT_ENTITIES if user_input.get(key)
            )):
                errors["base"] = "entity_unavailable"
            elif (int(todo.attributes.get("supported_features", 0)) & 69) != 69:
                # CREATE=1, UPDATE=4 and SET_DESCRIPTION=64 are required.
                errors["base"] = "unsupported_list"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=NAME, data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_AGENT): EntitySelector(EntitySelectorConfig(domain="conversation")),
                vol.Required(CONF_TODO): EntitySelector(EntitySelectorConfig(domain="todo")),
                **{vol.Optional(key): EntitySelector(EntitySelectorConfig(domain=domain))
                   for key, domain in CONTEXT_ENTITIES.items()},
            }),
            errors=errors,
        )
