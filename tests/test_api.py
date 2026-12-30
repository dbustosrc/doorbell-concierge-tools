"""Native HA API authorization, persistence and privacy regression tests."""

import asyncio
from datetime import datetime, timezone
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from homeassistant import loader
from homeassistant.components.conversation.chat_log import ChatLog, current_chat_log
from homeassistant.core import HomeAssistant, CoreState, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import llm
import voluptuous as vol

from custom_components.doorbell_concierge_tools.api import ConciergeAPI
from custom_components.doorbell_concierge_tools.const import DOMAIN
from custom_components.doorbell_concierge_tools import async_setup_entry


class ConciergeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        self.hass.state = CoreState.running
        loader.async_setup(self.hass)
        self.entry = SimpleNamespace(data={"conversation_agent":"conversation.concierge", "todo_entity":"todo.messages",
            "visit_sensor":"sensor.entrance", "zone_presence":"binary_sensor.outdoor",
            "ble_presence":"binary_sensor.ble", "apollo_online":"binary_sensor.apollo"},
            options={"frigate_zone":"test_zone", "message_language":"es"})
        self.api = ConciergeAPI(self.hass, self.entry)
        self.context = llm.LLMContext(platform="llama_cpp", context=None, language="es",
            assistant="conversation", device_id=None, agent_id="conversation.concierge")
        self.log = ChatLog(hass=self.hass, conversation_id="native-current", content=[
            SimpleNamespace(role="system",content="PRIVATE SYSTEM PROMPT"),
            SimpleNamespace(role="user",content="Soy Elena; deja este mensaje completo."),
            SimpleNamespace(role="assistant",content="¿Que deseas dejar?"),
            SimpleNamespace(role="user",content="Volvere mañana para entregar el libro."),
        ])
        self.log.turn_active = True
        self.token = current_chat_log.set(self.log)
        self.items = [{"uid":"unrelated","summary":"PRIVATE OTHER VISIT", "description":"OTHER SECRET", "status":"needs_action"}]
        self.calls = []
        self.drop_write = False
        self.read_failure = False
        async def get(call):
            self.calls.append(("get",dict(call.data)))
            if self.read_failure:return {}
            return {"todo.messages":{"items":[dict(item) for item in self.items]}}
        async def add(call):
            self.calls.append(("add",dict(call.data)))
            if not self.drop_write:
                self.items.append({"uid":"uid-"+str(len(self.items)), "summary":call.data["item"],
                    "description":call.data["description"], "status":"needs_action"})
        async def update(call):
            self.calls.append(("update",dict(call.data)))
            item=next(item for item in self.items if item["uid"]==call.data["item"])
            if not self.drop_write:
                item.update(description=call.data["description"])
                if "rename" in call.data:item["summary"]=call.data["rename"]
        self.hass.services.async_register("todo","get_items",get,supports_response=SupportsResponse.ONLY)
        self.hass.services.async_register("todo","add_item",add)
        self.hass.services.async_register("todo","update_item",update)
        self.instance = await self.api.async_get_api_instance(self.context)

    async def asyncTearDown(self):
        current_chat_log.reset(self.token)
        await self.hass.async_stop()
        self.temp.cleanup()

    async def invoke(self, suffix, args=None):
        name=DOMAIN+"__"+suffix
        result=await self.instance.async_call_tool(llm.ToolInput(tool_name=name, tool_args=args or {}))
        self.log.content.append(SimpleNamespace(role="tool_result",agent_id=self.api.agent,tool_name=name,result=result))
        return result

    async def save(self, text="Mensaje completo"):
        from custom_components.doorbell_concierge_tools.visitors import active_visitor
        if not active_visitor(self.log,self.api.agent):
            await self.invoke("begin_visitor",{"first_user_turn":1,"name":"Elena"})
        return await self.invoke("save_message", {"summary":text,"sender":"Elena"})

    async def test_api_exposes_only_seven_restricted_tools(self):
        self.assertEqual([tool.name for tool in self.instance.tools], [DOMAIN+"__"+name for name in
            ["save_message","message_status","get_entrance_context","corroborate_identity","inspect_entrance_scene","begin_visitor","request_conversation_end"]])
        self.assertTrue(all(tool.integration==DOMAIN for tool in self.instance.tools))

    async def test_other_agent_and_assistant_rejected_before_io(self):
        for field,value in [("agent_id","conversation.other"),("assistant","cloud.alexa")]:
            old=getattr(self.context,field);setattr(self.context,field,value)
            with self.assertRaises(HomeAssistantError):await self.api.async_get_api_instance(self.context)
            with self.assertRaises(HomeAssistantError):await self.save()
            setattr(self.context,field,old)
        self.assertFalse(self.calls)

    async def test_missing_inactive_and_foreign_log_rejected(self):
        for log in [None,SimpleNamespace(hass=self.hass,turn_active=False),SimpleNamespace(hass=object(),turn_active=True)]:
            token=current_chat_log.set(log)
            with self.assertRaises(HomeAssistantError):await self.save()
            current_chat_log.reset(token)
        self.assertFalse(self.calls)

    async def test_tool_args_cannot_choose_target_or_another_conversation(self):
        for key in ["entity_id","conversation_id","uid","template","service"]:
            with self.assertRaises(vol.Invalid):
                await self.invoke("save_message",{"summary":"Mensaje","sender":"Elena",key:"arbitrary"})
        self.assertFalse(self.calls)

    async def test_full_text_and_native_transcript_persist(self):
        text="Resumen: "+("á😀 datos útiles "*900)+"FIN"
        self.log.content.append(SimpleNamespace(role="user",content="TRANSCRIPCION "+("detalle "*1500)+"ULTIMO"))
        last_user_text=self.log.content[-1].content
        before=dict(self.items[0]);result=await self.save(text)
        self.assertTrue(result.data["saved"])
        saved=self.items[1]
        self.assertEqual(saved["summary"],"Elena — Recado");self.assertIn(text,saved["description"])
        self.assertIn(last_user_text,saved["description"])
        self.assertNotIn("PRIVATE SYSTEM PROMPT",saved["description"])
        self.assertEqual(self.items[0],before)
        self.assertTrue(all(data["entity_id"]=="todo.messages" for _,data in self.calls))

    async def test_repeated_and_corrected_message_updates_same_uid(self):
        first=await self.save("Martes a las diez")
        self.log.content.append(SimpleNamespace(role="user",content="Corrige: miércoles a las once."))
        second=await self.save("Miercoles a las once")
        self.assertEqual(first.data["uid"],second.data["uid"])
        self.assertTrue(second.data["updated"])
        self.assertEqual(len(self.items),2)
        self.assertIn("Corrige: miércoles a las once\\.",self.items[1]["description"])

    async def test_concurrent_calls_do_not_duplicate(self):
        await asyncio.gather(self.save(),self.save())
        self.assertEqual(len(self.items),2)

    async def test_status_never_returns_other_visits(self):
        result=await self.invoke("message_status")
        self.assertEqual(result.data,{"saved":False})
        await self.save()
        result=await self.invoke("message_status")
        self.assertNotIn("PRIVATE OTHER VISIT",str(result.data));self.assertNotIn("OTHER SECRET",str(result.data))
        self.assertTrue(result.data["saved"])

    async def test_read_failure_does_not_become_empty_list(self):
        self.read_failure=True
        with self.assertLogs("custom_components.doorbell_concierge_tools.api",level="ERROR"):
            with self.assertRaises(HomeAssistantError):await self.save()
        self.assertEqual([name for name,_ in self.calls],["get"])

    async def test_unverified_write_never_claims_success(self):
        self.drop_write=True
        with self.assertLogs("custom_components.doorbell_concierge_tools.api",level="ERROR"):
            with self.assertRaises(HomeAssistantError):await self.save()

    async def test_completed_item_is_owner_controlled(self):
        await self.save();self.items[1]["status"]="completed";before=dict(self.items[1])
        with self.assertLogs("custom_components.doorbell_concierge_tools.api",level="ERROR"):
            with self.assertRaises(HomeAssistantError):await self.save("Another message")
        self.assertEqual(self.items[1],before)

    async def test_ambiguous_marker_fails_closed(self):
        await self.save();self.items.append({**self.items[1],"uid":"duplicate"})
        with self.assertLogs("custom_components.doorbell_concierge_tools.api",level="ERROR"):
            with self.assertRaises(HomeAssistantError):await self.save()

    async def test_next_conversation_cannot_update_previous(self):
        first=await self.save();self.log.conversation_id="native-next"
        self.assertFalse((await self.invoke("message_status")).data["saved"])
        second=await self.save()
        self.assertNotEqual(first.data["uid"],second.data["uid"])

    async def test_context_is_allowlisted_and_identity_expires(self):
        now=datetime.now(timezone.utc).timestamp()
        self.hass.states.async_set("sensor.entrance","attending",{"expires_at":now+30,
            "person_count":1,"known_names":["Elena"],"group_status":"all_known", "frigate_health":"online",
            "conversation_state":{"messages":"PRIVATE HISTORY"},"resident_home":"PRIVATE RESIDENT"})
        self.hass.states.async_set("binary_sensor.outdoor","on")
        self.hass.states.async_set("person.owner","home")
        result=await self.invoke("get_entrance_context")
        self.assertEqual(result.data["visit_sensor"]["known_names"],["Elena"])
        self.assertTrue(result.data["interpretation"]["ble_is_anonymous"])
        self.assertNotIn("PRIVATE",str(result.data));self.assertNotIn("person.owner",str(result.data))
        self.hass.states.async_set("sensor.entrance","attending",{"expires_at":now-1,"known_names":["Elena"]})
        result=await self.invoke("get_entrance_context")
        self.assertFalse(result.data["visit_sensor"]["fresh"])
        self.assertEqual(result.data["visit_sensor"]["known_names"],[])
        with self.assertRaises(vol.Invalid):await self.invoke("get_entrance_context",{"entity_id":"person.owner"})
        self.assertFalse(self.calls)

    async def test_registration_cleanup_has_only_admin_finalization_no_entities(self):
        unload=[];entry=SimpleNamespace(data=self.entry.data,async_on_unload=unload.append)
        await async_setup_entry(self.hass,entry)
        self.assertIn(DOMAIN,[api.id for api in llm.async_get_apis(self.hass)])
        self.assertEqual(set(self.hass.services.async_services()[DOMAIN]),{"finalize_turn"})
        self.assertEqual(len(unload),2)
        for callback in unload:callback()
        self.assertNotIn(DOMAIN,[api.id for api in llm.async_get_apis(self.hass)])
        self.assertNotIn(DOMAIN,self.hass.services.async_services())
