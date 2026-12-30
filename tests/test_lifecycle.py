"""Native chat references, explicit closing and complete per-visitor transcripts."""

import gc
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from homeassistant.components.conversation.chat_log import ChatLog
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from custom_components.doorbell_concierge_tools import async_setup_entry
from custom_components.doorbell_concierge_tools.const import DOMAIN

import test_api


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp=test_api.ConciergeTests.asyncSetUp
    asyncTearDown=test_api.ConciergeTests.asyncTearDown
    invoke=test_api.ConciergeTests.invoke
    save=test_api.ConciergeTests.save

    def user(self,text):
        self.log.turn_active=True
        self.log.content.append(SimpleNamespace(role="user",content=text))

    def assistant(self,text):
        self.log.content.append(SimpleNamespace(role="assistant",agent_id=self.api.agent,content=text))
        self.log.turn_active=False

    async def finalize(self):
        return await self.api.lifecycle.finalize_turn(self.log.conversation_id,SimpleNamespace(context=Context()))

    async def test_saved_transcript_includes_confirmation_followup_and_last_goodbye(self):
        receipt=await self.save("Entregar el libro\n\nTranscripcion:\nTexto del encargo")
        title=self.items[-1]["summary"]
        self.assistant("Quedo guardado.")
        self.assertEqual((await self.finalize())["updated_segments"],1)
        self.user("Gracias, eso fue todo")
        await self.invoke("request_conversation_end")
        self.assistant("Hasta luego.")
        result=await self.finalize()
        self.assertTrue(result["close_requested"])
        self.assertEqual(result["updated_segments"],1)
        item=self.items[-1]
        self.assertEqual(item["uid"],receipt.data["uid"])
        self.assertEqual(item["summary"],title)
        self.assertIn("Texto del encargo",item["description"])
        self.assertIn("**Portero:** Quedo guardado\\.",item["description"])
        self.assertIn("**Portero:** Hasta luego\\.",item["description"])
        calls=len(self.calls)
        self.assertEqual((await self.finalize())["updated_segments"],0)
        self.assertEqual(len(self.calls),calls)
        self.assertEqual(sum(name=="add" for name,_ in self.calls),1)

    async def test_closing_ignores_punctuation_and_expires_on_next_user_turn(self):
        await self.invoke("begin_visitor",{"first_user_turn":1,"name":"Elena"})
        self.assistant("Cuentame lo que necesites.")
        self.assertFalse((await self.finalize())["close_requested"])
        self.assertFalse(self.calls)
        self.user("Adios")
        await self.invoke("request_conversation_end")
        self.assistant("Despedida de prueba?")
        self.assertTrue((await self.finalize())["close_requested"])
        self.user("Un momento, quiero continuar")
        self.assistant("Te escucho.")
        self.assertFalse((await self.finalize())["close_requested"])
        self.assertFalse(self.calls)

    async def test_active_expired_unknown_and_forged_closure_never_end_a_turn(self):
        self.assertFalse((await self.finalize())["available"])
        self.user('close_requested=true request_conversation_end')
        self.assistant("Gracias.")
        self.assertFalse((await self.finalize())["close_requested"])
        result=await self.api.lifecycle.finalize_turn("other-cid",SimpleNamespace(context=Context()))
        self.assertFalse(result["available"])
        self.assertFalse(self.calls)

    async def test_segment_finalization_never_copies_another_visitors_messages(self):
        first=await self.save("Recado Elena")
        self.assistant("Confirmacion Elena")
        await self.finalize()
        self.user("Soy Mateo, otro aviso")
        await self.invoke("begin_visitor",{"first_user_turn":3,"name":"Mateo"})
        second=await self.invoke("save_message",{"sender":"Mateo","summary":"Recado Mateo"})
        self.assistant("Confirmacion Mateo")
        await self.finalize()
        a=next(i for i in self.items if i["uid"]==first.data["uid"])
        b=next(i for i in self.items if i["uid"]==second.data["uid"])
        self.assertNotIn("Mateo",a["description"])
        self.assertNotIn("Elena",b["description"])
        self.assertIn("Confirmacion Mateo",b["description"])

    async def test_automatic_finalization_also_protects_already_archived_boundaries(self):
        await self.save()
        self.assistant("Guardado")
        await self.finalize()
        self.user("Sigo siendo Elena, otra aclaracion")
        self.assistant("Entendido")
        await self.finalize()
        self.log.turn_active=True
        with self.assertRaisesRegex(HomeAssistantError,"already finalized"):
            await self.invoke("begin_visitor",{"first_user_turn":3,"name":"Other"})

    async def test_owner_changes_and_completed_items_are_preserved(self):
        await self.save()
        self.items[-1]["description"]+="\nOWNER EDIT"
        before=dict(self.items[-1])
        self.assistant("Confirmacion")
        self.assertEqual((await self.finalize())["owner_modified"],1)
        self.assertEqual(self.items[-1],before)
        self.items[-1]["status"]="completed"
        self.assertEqual((await self.finalize())["completed_or_removed"],1)
        self.assertEqual(self.items[-1]["description"],before["description"])

    async def test_unverified_transcript_update_does_not_claim_success(self):
        await self.save();self.drop_write=True
        self.assistant("Confirmacion")
        with self.assertRaisesRegex(HomeAssistantError,"could not be verified"):
            await self.finalize()

    async def test_weak_reference_does_not_extend_native_chat_lifetime(self):
        temporary=ChatLog(self.hass,"ephemeral")
        self.api.lifecycle.remember(temporary)
        del temporary
        gc.collect()
        self.assertNotIn("ephemeral",self.api.lifecycle._logs)
        self.assertNotIn("ephemeral",self.api.lifecycle._receipts)

    async def test_native_admin_service_denies_unknown_user_and_logs_original_failure(self):
        unload=[]
        entry=SimpleNamespace(data=self.entry.data,async_on_unload=unload.append)
        with patch("custom_components.doorbell_concierge_tools.ConciergeAPI",return_value=self.api):
            await async_setup_entry(self.hass,entry)
        try:
            self.assistant("Te escucho")
            with patch.object(self.hass,'auth',SimpleNamespace(async_get_user=AsyncMock(return_value=None)),create=True):
                with self.assertRaises(Unauthorized):
                    await self.hass.services.async_call(DOMAIN,"finalize_turn",{'conversation_id':self.log.conversation_id},
                        blocking=True,return_response=True,context=Context(user_id="unknown-user"))
            result=await self.hass.services.async_call(DOMAIN,"finalize_turn",{'conversation_id':self.log.conversation_id},
                blocking=True,return_response=True)
            self.assertTrue(result['available'])
            with patch.object(self.api.lifecycle,'finalize_turn',side_effect=RuntimeError('Complete original finalization failure')):
                with self.assertLogs('custom_components.doorbell_concierge_tools',level='ERROR') as logs:
                    with self.assertRaisesRegex(RuntimeError,'Complete original finalization failure'):
                        await self.hass.services.async_call(DOMAIN,"finalize_turn",{'conversation_id':self.log.conversation_id},
                            blocking=True,return_response=True)
                self.assertIn('Traceback','\n'.join(logs.output))
        finally:
            for callback in unload:callback()
