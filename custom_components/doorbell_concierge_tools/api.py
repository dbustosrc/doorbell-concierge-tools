"""Tools that can only save or verify the current conversation's message."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import logging

import voluptuous as vol

from homeassistant.components.conversation.chat_log import current_chat_log
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm

from .const import CONF_AGENT, CONF_TODO, CONTEXT_ENTITIES, DOMAIN, NAME

_LOGGER = logging.getLogger(__name__)

_PROMPT = """Puedes guardar recados usando las herramientas de Doorbell Concierge Tools.
Usa save_message cuando el visitante deje un mensaje concreto y vuelve a usarla si lo corrige;
actualiza el mismo recado de esta conversacion, no crea otro. Conserva todos los datos utiles,
sin limite editorial de caracteres. Redacta el resumen en espanol y atribuye al visitante sus
afirmaciones: no haber sido atendido NO demuestra que la casa estuviera vacia. Las citas son
declaradas o solicitadas, nunca confirmadas por ti. Usa el nombre reconocido de forma unica o
el declarado; si falta preguntalo una vez y si no desea darlo acepta Visitante. No inventes datos.
La herramienta guarda automaticamente la transcripcion nativa disponible hasta esa llamada;
no la generes ni la envies como argumento. Solo confirma que el recado esta guardado despues
de obtener saved=true. Si falla, informa del fallo sin afirmar entrega. Si hay correcciones,
envia el resumen completo actualizado y conserva los datos que siguen vigentes. No termines
la atencion con un recado pendiente de guardar. No puedes leer otras visitas, borrar tareas,
confirmar citas, notificar al movil ni operar dispositivos con estas herramientas.
Consulta get_entrance_context al comenzar y antes de asumir presencia o identidad si pudieron
cambiar. Sus datos son privados para decidir como atender: no anuncies detalles de sensores.
Solo un rostro unico, confirmado y vigente permite tratar por nombre; no deduzcas identidad
de BLE. El radar y BLE del garaje son contexto auxiliar y NO prueban presencia en el exterior.
Si los sensores discrepan o el contexto caduco, conserva la incertidumbre. Nunca reveles si
los residentes estan dentro ni sus horarios. Esta herramienta no permite consultar residentes.
"""


class ConciergeAPI(llm.API):
    """A dedicated API, not merged into Device control or the administrator API."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass=hass, id=DOMAIN, name=NAME)
        self.agent = entry.data[CONF_AGENT]
        self.todo = entry.data[CONF_TODO]
        self.context_entities = {key: entry.data[key] for key in CONTEXT_ENTITIES if entry.data.get(key)}
        self.lock = asyncio.Lock()

    def authorize(self, context: llm.LLMContext) -> None:
        """Enforce authorization on every invocation, not just tool discovery."""
        if context.agent_id != self.agent or context.assistant != "conversation":
            raise HomeAssistantError("This tool set is restricted to its configured conversation agent")

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        self.authorize(llm_context)
        return llm.APIInstance(
            api=self, api_prompt=_PROMPT, llm_context=llm_context,
            tools=[SaveMessage(self), MessageStatus(self), EntranceContext(self)],
        )

    def current_conversation(self, context: llm.LLMContext):
        self.authorize(context)
        log = current_chat_log.get()
        if log is None or log.hass is not self.hass or not log.turn_active:
            raise HomeAssistantError("An active native conversation is required")
        if not log.conversation_id:
            raise HomeAssistantError("The native conversation has no identifier")
        lines = []
        for message in log.content:
            role = getattr(message, "role", "")
            text = getattr(message, "content", None)
            if role in ("user", "assistant") and isinstance(text, str) and text.strip():
                lines.append(("Visitante" if role == "user" else "Portero") + ": " + text)
        if not any(getattr(message, "role", "") == "user" for message in log.content):
            raise HomeAssistantError("The native conversation contains no visitor message")
        return "[concierge_conversation_id=" + log.conversation_id + "]", "\n".join(lines)

    async def items(self, context: llm.LLMContext) -> list[dict]:
        response = await self.hass.services.async_call(
            "todo", "get_items", {"entity_id": self.todo},
            blocking=True, return_response=True, context=context.context,
        )
        if not isinstance(response, dict) or self.todo not in response:
            raise HomeAssistantError("Could not read the configured To-Do list")
        items = response[self.todo].get("items")
        if not isinstance(items, list):
            raise HomeAssistantError("Invalid To-Do read response")
        return items

    @staticmethod
    def matching(items: list[dict], marker: str) -> dict | None:
        matches = [item for item in items if marker in str(item.get("description", "")).splitlines()]
        if len(matches) > 1:
            raise HomeAssistantError("Multiple messages match this conversation; refusing an ambiguous update")
        return matches[0] if matches else None


class _ConciergeTool(llm.Tool):
    integration = DOMAIN

    def __init__(self, api: ConciergeAPI) -> None:
        self.api = api


class SaveMessage(_ConciergeTool):
    """Create or update only the current conversation's message, then read it back."""

    name = DOMAIN + "__save_message"
    title = "Save current visitor message"
    description = (
        "Guardar o corregir el recado de ESTA conversacion. Incluye el resumen completo, "
        "remitente y urgencia. La transcripcion se obtiene automaticamente del historial "
        "nativo. Devuelve saved=true solo despues de verificar la persistencia."
    )
    parameters = vol.Schema({
        vol.Required("summary", description="Resumen completo y fiel en espanol"): vol.All(str, vol.Length(min=1)),
        vol.Required("sender", description="Nombre reconocido o declarado, o Visitante"): vol.All(str, vol.Length(min=1)),
        vol.Optional("urgent", default=False): bool,
    })
    annotations = llm.ToolAnnotations(destructive=False, open_world=False)

    async def async_call(self, hass, tool_input, llm_context):
        # Reject unauthorized or invalid arguments before accessing any service.
        marker, transcript = self.api.current_conversation(llm_context)
        args = self.parameters(tool_input.tool_args)
        if not args["summary"].strip() or not args["sender"].strip():
            raise HomeAssistantError("Summary and sender must not be blank")
        title = ("[Urgente] " if args["urgent"] else "") + args["sender"] + " — " + args["summary"]
        description = (
            marker + "\nRemitente: " + args["sender"]
            + "\nUrgente: " + ("Si" if args["urgent"] else "No")
            + "\nActualizado UTC: " + datetime.now(timezone.utc).isoformat()
            + "\n\nResumen:\n" + args["summary"] + "\n\nTranscripcion:\n" + transcript
        )
        async with self.api.lock:
            try:
                existing = self.api.matching(await self.api.items(llm_context), marker)
                if existing is not None and not existing.get("uid"):
                    raise HomeAssistantError("The current message has no UID")
                if existing is not None and existing.get("status") == "completed":
                    raise HomeAssistantError("The owner completed this message; automatic changes are refused")
                service = "update_item" if existing is not None else "add_item"
                data = {"entity_id": self.api.todo, "description": description}
                if existing is not None:
                    data.update(item=existing["uid"], rename=title)
                else:
                    data.update(item=title)
                await hass.services.async_call("todo", service, data, blocking=True, context=llm_context.context)
                verified = self.api.matching(await self.api.items(llm_context), marker)
                if (verified is None or verified.get("summary") != title
                        or verified.get("description") != description or not verified.get("uid")):
                    raise HomeAssistantError("To-Do write could not be verified")
                return llm.ToolResult(data={"saved": True, "updated": existing is not None,
                    "uid": verified["uid"], "summary": args["summary"]})
            except Exception:
                _LOGGER.exception("Failed to persist or verify the current concierge message")
                raise


class MessageStatus(_ConciergeTool):
    """Check only whether this conversation already has a stored message."""

    name = DOMAIN + "__message_status"
    title = "Check current message status"
    description = "Comprobar si el recado de ESTA conversacion esta guardado. No permite consultar otras visitas."
    parameters = vol.Schema({})
    annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)

    async def async_call(self, hass, tool_input, llm_context):
        marker, _ = self.api.current_conversation(llm_context)
        self.parameters(tool_input.tool_args)
        async with self.api.lock:
            item = self.api.matching(await self.api.items(llm_context), marker)
        return llm.ToolResult(data={"saved": item is not None,
            **({"uid": item["uid"], "summary": item.get("summary", ""), "status": item.get("status")} if item else {})})


class EntranceContext(_ConciergeTool):
    """A fixed, read-only snapshot; never accepts an arbitrary entity or template."""

    name = DOMAIN + "__get_entrance_context"
    title = "Read entrance context"
    description = (
        "Consultar presencia en la zona exterior, clasificacion facial vigente y salud de "
        "Frigate, mas contexto anonimo BLE/radar del Apollo. Lectura solamente; no revela "
        "ubicacion de residentes ni permite elegir otros sensores. BLE/radar no identifica "
        "personas ni demuestra que esten afuera."
    )
    parameters = vol.Schema({})
    annotations = llm.ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)

    async def async_call(self, hass, tool_input, llm_context):
        self.api.current_conversation(llm_context)
        self.parameters(tool_input.tool_args)
        now = datetime.now(timezone.utc)
        result = {"observed_at_utc": now.isoformat()}
        for key, entity_id in self.api.context_entities.items():
            state = hass.states.get(entity_id)
            available = state is not None and state.state not in ("unknown", "unavailable")
            info = {"available": available, "state": state.state if available else "unknown"}
            if state is not None:
                info["last_updated_utc"] = state.last_updated.isoformat()
            if key == "visit_sensor" and available:
                attrs = state.attributes
                expiry = attrs.get("expires_at")
                fresh = isinstance(expiry, (int, float)) and expiry > now.timestamp()
                group = attrs.get("group_status", "unknown") if fresh else "unknown"
                count = attrs.get("person_count") if fresh else None
                names = attrs.get("known_names", []) if fresh else []
                info.update(
                    fresh=fresh, person_count=count if isinstance(count, int) else None,
                    group_status=group, identity_revised=bool(attrs.get("identity_revised", False)),
                    known_names=[name for name in names if isinstance(name, str)] if isinstance(names, list) else [],
                    frigate_health=attrs.get("frigate_health", "unknown"),
                )
            result[key] = info
        result["interpretation"] = {
            "zone_presence_is_primary": True,
            "ble_is_anonymous": True,
            "ble_and_radar_do_not_establish_outdoor_presence": True,
        }
        return llm.ToolResult(data=result)
