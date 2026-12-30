"""Private settings, native forms, migrations and effective tool behavior."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, PropertyMock, patch

from homeassistant.core import SupportsResponse
import voluptuous as vol

from custom_components.doorbell_concierge_tools import async_migrate_entry
from custom_components.doorbell_concierge_tools.api import ConciergeAPI
from custom_components.doorbell_concierge_tools.config_flow import ConciergeConfigFlow, ConciergeOptionsFlow, validate_options
from custom_components.doorbell_concierge_tools.settings import (
    DEFAULT_OPTIONS, DEFAULT_TOOL_INSTRUCTIONS, DEFAULT_VISION_INSTRUCTIONS, OPTIONS_SCHEMA,
)
from custom_components.doorbell_concierge_tools.evidence import observation

import test_api


class SettingsValidationTests(unittest.TestCase):
    def test_private_prompts_are_unlimited_and_not_replaced_by_defaults(self):
        prompt = "Custom private instructions " * 2000
        values = OPTIONS_SCHEMA({"tool_instructions": prompt, "vision_instructions": "Custom visual task"})
        self.assertEqual(values["tool_instructions"], prompt)
        self.assertEqual(values["vision_instructions"], "Custom visual task")
        self.assertEqual(values["frigate_zone"], "")
        self.assertEqual(values["message_language"], "auto")

    def test_budgets_are_positive_finite_and_have_no_artificial_upper_bound(self):
        for key in ["evidence_max_age_seconds", "vision_timeout_seconds"]:
            for invalid in [True, 0, -1, float("inf"), float("nan"), "not a number"]:
                with self.assertRaises(vol.Invalid): OPTIONS_SCHEMA({key: invalid})
            self.assertEqual(OPTIONS_SCHEMA({key: 0.25})[key], 0.25)
            self.assertEqual(OPTIONS_SCHEMA({key: 100000})[key], 100000)

    def test_zone_is_explicit_when_facial_evidence_is_configured(self):
        with self.assertRaises(vol.Invalid): validate_options({}, {"face_evidence": "sensor.face"})
        self.assertEqual(validate_options({"frigate_zone": "  test_zone  "},
            {"face_evidence": "sensor.face"})["frigate_zone"], "test_zone")

    def test_configured_evidence_age_is_used(self):
        now = datetime.now(timezone.utc)
        old = (now - timedelta(seconds=150)).isoformat()
        self.assertFalse(observation(old, now, 120)["fresh"])
        self.assertTrue(observation(old, now, 180)["fresh"])


class SettingsBehaviorTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_api.ConciergeTests.asyncSetUp
    asyncTearDown = test_api.ConciergeTests.asyncTearDown
    invoke = test_api.ConciergeTests.invoke
    save = test_api.ConciergeTests.save

    async def test_native_options_form_edits_both_prompts_zone_and_budgets(self):
        flow = ConciergeOptionsFlow()
        flow.hass = self.hass
        with patch.object(ConciergeOptionsFlow, "config_entry", new_callable=PropertyMock,
                return_value=self.entry):
            form = await flow.async_step_init()
            keys = {k.schema for k in form["data_schema"].schema}
            self.assertEqual(keys, set(DEFAULT_OPTIONS))
            values = {**DEFAULT_OPTIONS, "frigate_zone": "custom_zone", "tool_instructions": "Private prompt",
                "vision_instructions": "Private visual instructions", "evidence_max_age_seconds": 300,
                "vision_timeout_seconds": 90, "message_language": "en"}
            result = await flow.async_step_init(values)
        self.assertEqual(result["data"], values)

    async def test_reconfigure_cannot_add_facial_evidence_without_configuring_zone(self):
        flow = ConciergeConfigFlow()
        flow.hass = self.hass
        entry = SimpleNamespace(data=self.entry.data, options={})
        with patch.object(flow, "_get_reconfigure_entry", return_value=entry), \
                patch.object(flow, "_validate", return_value={}):
            result = await flow.async_step_reconfigure({**self.entry.data, "face_evidence": "sensor.face"})
        self.assertEqual(result["errors"], {"base": "invalid_settings"})

    async def test_custom_tool_prompt_is_sent_without_weakening_authorization(self):
        self.entry.options["tool_instructions"] = "User configured instructions " * 300
        api = ConciergeAPI(self.hass, self.entry)
        instance = await api.async_get_api_instance(self.context)
        self.assertEqual(instance.api_prompt, self.entry.options["tool_instructions"])
        self.context.agent_id = "conversation.other"
        with self.assertRaises(Exception): await api.async_get_api_instance(self.context)
        self.assertFalse(self.calls)

    async def test_custom_vision_prompt_and_timeout_are_used_without_changing_attachment(self):
        self.api.vision_task = "ai_task.vision"
        self.api.context_entities["entrance_camera"] = "camera.entry"
        self.hass.states.async_set("camera.entry", "idle")
        self.api.settings["vision_instructions"] = "Configured visual task: "
        self.api.settings["vision_timeout_seconds"] = 91
        calls = []
        async def vision(call):
            calls.append(dict(call.data))
            return {"data": {"answer": "A package", "uncertainty": ""}}
        self.hass.services.async_register("ai_task", "generate_data", vision,
            supports_response=SupportsResponse.ONLY)
        from custom_components.doorbell_concierge_tools import api as module
        with patch.object(module.asyncio, "timeout", wraps=module.asyncio.timeout) as timeout:
            await self.invoke("inspect_entrance_scene", {"question": "What is visible?"})
        timeout.assert_called_once_with(91)
        self.assertEqual(calls[0]["instructions"], 'Configured visual task: "What is visible?"')
        self.assertEqual(calls[0]["attachments"][0]["media_content_id"], "media-source://camera/camera.entry")

    async def test_no_implicit_bermuda_area(self):
        self.log.content[-1].content = "Soy Elena"
        self.api.profiles = [{"aliases": ["Elena"], "bermuda_area": "sensor.area"}]
        self.hass.states.async_set("sensor.area", "Example")
        result = await self.invoke("corroborate_identity", {"declared_name": "Elena"})
        self.assertIsNone(result.data["signals"]["bermuda_area"]["entrance_area_match"])

    async def test_english_document_finalization_keeps_original_language_and_uid(self):
        self.api.settings["message_language"] = "en"
        receipt = await self.save("Please return the book")
        self.log.content.append(SimpleNamespace(role="assistant", agent_id=self.api.agent, content="Saved."))
        self.log.turn_active = False
        self.api.settings["message_language"] = "es"
        result = await self.api.lifecycle.finalize_turn(self.log.conversation_id,
            SimpleNamespace(context=self.context.context))
        item = self.items[-1]
        self.assertEqual(result["updated_segments"], 1)
        self.assertEqual(item["uid"], receipt.data["uid"])
        self.assertEqual(item["summary"], "Elena — Message")
        self.assertIn("## Conversation", item["description"])
        self.assertIn("**Concierge:** Saved\\.", item["description"])

    async def test_automatic_language_uses_conversation_then_home_assistant(self):
        self.api.settings["message_language"] = "auto"
        self.context.language = "es-EC"
        self.assertEqual(self.api.message_language(self.context), "es")
        self.context.language = "en-GB"
        self.assertEqual(self.api.message_language(self.context), "en")

    async def test_legacy_migration_preserves_sources_and_existing_options(self):
        data = {"conversation_agent": "conversation.test", "todo_entity": "todo.test",
            "identity_profiles": [{"aliases": ["Example"], "bermuda_area": "sensor.area"},
                {"aliases": ["Other"], "bermuda_area": "sensor.other", "entrance_area": "Custom area"}]}
        original = deepcopy(data)
        entry = SimpleNamespace(version=1, minor_version=1, data=data, options={"vision_timeout_seconds": 95})
        update = MagicMock()
        hass = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=update))
        self.assertTrue(await async_migrate_entry(hass, entry))
        values = update.call_args.kwargs
        self.assertEqual(data, original)
        self.assertEqual(values["data"]["conversation_agent"], original["conversation_agent"])
        self.assertEqual(values["data"]["identity_profiles"][1]["entrance_area"], "Custom area")
        self.assertEqual(values["options"]["tool_instructions"], DEFAULT_TOOL_INSTRUCTIONS)
        self.assertEqual(values["options"]["vision_instructions"], DEFAULT_VISION_INSTRUCTIONS)
        self.assertEqual(values["options"]["vision_timeout_seconds"], 95)
        self.assertEqual(values["options"]["message_language"], "es")
        self.assertTrue(values["data"]["identity_profiles"][0]["entrance_area"])
        self.assertEqual(values["minor_version"], 2)
        entry.minor_version = 2
        update.reset_mock()
        self.assertTrue(await async_migrate_entry(hass, entry))
        update.assert_not_called()
