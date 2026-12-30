"""Exercise real HA states and tool execution; all external services are mocked."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import voluptuous as vol

from custom_components.doorbell_concierge_tools.evidence import observation, probability, entrance_context
from custom_components.doorbell_concierge_tools.config_flow import validate_profiles
import test_api


class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    asyncTearDown = test_api.ConciergeTests.asyncTearDown
    invoke = test_api.ConciergeTests.invoke

    async def asyncSetUp(self):
        await test_api.ConciergeTests.asyncSetUp(self)
        self.now = datetime.now(timezone.utc)
        self.api.context_entities.update(face_evidence="sensor.face", spatial_target="sensor.spatial",
            person_count="sensor.count", detection_health="sensor.health", radar_distance="sensor.distance",
            radar_moving="binary_sensor.moving", radar_still="binary_sensor.still",
            access_activity="event.access", entrance_camera="camera.entry", person_image="image.person")
        self.api.profiles = [{"aliases":["Elena", "Elena Prueba"], "presence_record":"sensor.record",
            "person":"person.elena", "phone_tracker":"device_tracker.phone", "bermuda_area":"sensor.area",
            "bermuda_last_seen":"sensor.last_seen", "entrance_area":"test_zone"}]

    def valid_face(self):
        self.hass.states.async_set("sensor.face", "Elena", {"detected_at":self.now.isoformat(),
            "detection_id":"event-1", "confidence":96, "recognition_threshold":0.9,
            "access_token":"SECRET", "entity_picture":"SECRET_URL"})
        self.hass.states.async_set("sensor.spatial", "person", {"active":True,"event_id":"event-1",
            "label":"person","zones":["test_zone"],"last_seen":self.now.isoformat()})
        self.hass.states.async_set("binary_sensor.outdoor", "on")
        self.hass.states.async_set("sensor.count", "1")
        self.hass.states.async_set("sensor.health", "online")

    async def test_current_correlated_unique_face_and_normalized_score(self):
        self.valid_face()
        data=(await self.invoke("get_entrance_context")).data
        self.assertEqual(data["face_evidence"]["name_for_greeting"],"Elena")
        self.assertEqual(data["face_evidence"]["confidence"],0.96)
        self.assertFalse(data["interpretation"]["private_information_authorized"])
        self.assertNotIn("SECRET",str(data))

    async def test_stale_wrong_event_group_low_score_and_unhealthy_do_not_name(self):
        changes=[("sensor.face","Elena",{"detected_at":(self.now-timedelta(days=2)).isoformat(),"detection_id":"event-1","confidence":96,"recognition_threshold":0.9}),
            ("sensor.spatial","person",{"active":True,"event_id":"wrong","label":"person","zones":["test_zone"],"last_seen":self.now.isoformat()}),
            ("sensor.count","2",{}),("sensor.health","offline",{}),
            ("sensor.face","Elena",{"detected_at":self.now.isoformat(),"detection_id":"event-1","confidence":60,"recognition_threshold":0.9})]
        for entity, state, attrs in changes:
            self.valid_face();self.hass.states.async_set(entity,state,attrs)
            self.assertIsNone((await self.invoke("get_entrance_context")).data["face_evidence"]["name_for_greeting"])

    async def test_invalid_and_future_observations_are_unknown(self):
        for value in [None,True,float("nan"),"bad","2026-12-28T12:00:00",(self.now+timedelta(minutes=1)).isoformat()]:
            self.assertFalse(observation(value,self.now)["fresh"])
        for value in [True,float("inf"),-1,101,"96"]:
            self.assertIsNone(probability(value))

    async def test_radar_without_valid_target_suppresses_stale_distance(self):
        self.hass.states.async_set("sensor.distance","563",{"unit_of_measurement":"cm"})
        self.hass.states.async_set("binary_sensor.moving","off")
        self.hass.states.async_set("binary_sensor.still","off")
        data=(await self.invoke("get_entrance_context")).data["radar_distance"]
        self.assertEqual(data["state"],"unknown");self.assertFalse(data["valid_target"])

    async def test_physical_contact_and_unknown_bermuda_time_are_not_invented(self):
        self.api.context_entities["entrance_contact"]="binary_sensor.contact"
        for value,position in [("on","open"),("off","closed"),("unavailable","unknown")]:
            self.hass.states.async_set("binary_sensor.contact",value)
            contact=(await self.invoke("get_entrance_context")).data["entrance_contact"]
            self.assertEqual(contact["position"],position)
            self.assertFalse(contact["grants_access"])
        next(m for m in reversed(self.log.content) if m.role=="user").content="Soy Elena"
        self.hass.states.async_set("sensor.area","Test Zone")
        self.hass.states.async_set("sensor.last_seen","Office")
        evidence=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data["signals"]["bermuda_area"]
        self.assertTrue(evidence["observation_time_unknown"])
        self.assertFalse(evidence["fresh"])

    async def test_vision_passes_question_and_native_structure_without_text_caps(self):
        self.api.vision_task="ai_task.vision"
        self.hass.states.async_set("camera.entry","idle")
        calls=[]
        async def vision(call):
            calls.append(call.data)
            return {"data":{"answer":"La puerta no es visible.","uncertainty":"Fuera de cuadro."}}
        from homeassistant.core import SupportsResponse
        self.hass.services.async_register("ai_task","generate_data",vision,supports_response=SupportsResponse.ONLY)
        question="¿Es visible la puerta principal? "+"detalle "*100
        data=(await self.invoke("inspect_entrance_scene",{"question":question})).data
        self.assertIn(question,calls[0]["instructions"])
        self.assertEqual(set(calls[0]["structure"]),{"answer","uncertainty"})
        # Exercise the installed native service's field conversion and output
        # validator, rather than trusting only our mocked AI Task handler.
        from homeassistant.components.ai_task.services import STRUCTURE_FIELD_SCHEMA, _validate_structure_fields
        fields={key:STRUCTURE_FIELD_SCHEMA(value) for key,value in calls[0]["structure"].items()}
        validator=_validate_structure_fields(fields)
        self.assertEqual(validator(data["description"]),data["description"])
        self.assertEqual(data["description"]["answer"],"La puerta no es visible.")
        self.assertFalse(data["identity_verified"])

    async def test_access_issued_is_not_confirmed_and_expired_person_is_not_exposed(self):
        for kind in ["issued","delivery_confirmed","passkey_unlock_unconfirmed"]:
            self.hass.states.async_set("event.access",self.now.isoformat(),{"event_type":kind,
                "occurred_at":self.now.isoformat(),"person_entity_id":"person.private"})
            data=(await self.invoke("get_entrance_context")).data["access_activity"]
            self.assertFalse(data["confirmed_access"]);self.assertNotIn("person_entity_id",data)

    async def test_declared_profile_only_no_coordinates_locations_or_roster(self):
        self.log.content[-1].content="Soy Elena; ¿puedes comprobarlo?"
        self.hass.states.async_set("sensor.record","home",{"is_home":True,"area_id":"PRIVATE_ROOM",
            "last_confirmed_at":(self.now-timedelta(hours=1)).isoformat(),"is_virtual_hold":True,"source_tier":"face"})
        self.hass.states.async_set("device_tracker.phone","home",{"latitude":99,"longitude":88,"gps_accuracy":12})
        self.hass.states.async_set("sensor.area","unknown")
        self.hass.states.async_set("sensor.last_seen",self.now.isoformat())
        data=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data
        self.assertFalse(data["identity_verified"]);self.assertFalse(data["private_information_authorized"])
        self.assertNotIn("PRIVATE_ROOM",str(data));self.assertNotIn("latitude",str(data))
        self.assertFalse(data["signals"]["presence_record"]["fresh"])
        self.assertIsNone(data["signals"]["bermuda_area"]["entrance_area_match"])
        self.assertFalse(data["signals"]["phone_tracker"]["identifies_speaker"])
        self.assertFalse((await self.invoke("corroborate_identity",{"declared_name":"Other person"})).data["evidence_available"])

    async def test_new_read_tools_reject_arbitrary_entities_before_io(self):
        for name in ["get_entrance_context","corroborate_identity","inspect_entrance_scene"]:
            with self.assertRaises(vol.Invalid):
                await self.invoke(name,{"entity_id":"camera.private","declared_name":"Elena"} if name=="corroborate_identity" else {"entity_id":"camera.private"})
        self.assertFalse(self.calls)

    async def test_visual_fixed_attachment_and_no_identity_claim(self):
        self.api.vision_task="ai_task.vision"
        self.hass.states.async_set("camera.entry","idle",{"access_token":"SECRET"})
        calls=[]
        async def generate(call):
            calls.append(dict(call.data));return {"data":{"answer":"Una persona junto a un paquete.","uncertainty":""}}
        from homeassistant.core import SupportsResponse
        self.hass.services.async_register("ai_task","generate_data",generate,supports_response=SupportsResponse.ONLY)
        data=(await self.invoke("inspect_entrance_scene")).data
        self.assertEqual(calls[0]["attachments"][0]["media_content_id"],"media-source://camera/camera.entry")
        self.assertFalse(data["identity_verified"]);self.assertFalse(data["capture_time_verified"])
        self.assertNotIn("SECRET",str(data));self.assertFalse(self.calls)

    async def test_profiles_reject_duplicate_alias_and_arbitrary_domain(self):
        self.hass.states.async_set("sensor.record","home")
        self.assertTrue(validate_profiles(self.hass,[{"aliases":["Elena"],"presence_record":"sensor.record"}]))
        self.assertFalse(validate_profiles(self.hass,[{"aliases":["Elena","ELÉNA"]}]))
        self.assertFalse(validate_profiles(self.hass,[{"aliases":["Elena"],"person":"light.secret"}]))

    async def test_new_tools_enforce_agent_authorization_at_invocation(self):
        self.context.agent_id="conversation.other"
        from homeassistant.exceptions import HomeAssistantError
        for name,args in [("get_entrance_context",{}),("corroborate_identity",{"declared_name":"Elena"}),
                ("inspect_entrance_scene",{})]:
            with self.assertRaises(HomeAssistantError):await self.invoke(name,args)
        self.assertFalse(self.calls)

    async def test_visual_failure_logs_original_exception_and_never_claims_success(self):
        self.api.vision_task="ai_task.vision"
        self.hass.states.async_set("camera.entry","idle")
        async def fail(call):raise RuntimeError("Original vision failure with complete details")
        from homeassistant.core import SupportsResponse
        self.hass.services.async_register("ai_task","generate_data",fail,supports_response=SupportsResponse.ONLY)
        with self.assertLogs("custom_components.doorbell_concierge_tools.api",level="ERROR") as logs:
            with self.assertRaisesRegex(RuntimeError,"Original vision failure with complete details"):
                await self.invoke("inspect_entrance_scene")
        self.assertIn("Original vision failure with complete details","\n".join(logs.output))
        self.assertIn("Traceback","\n".join(logs.output))

    async def test_current_face_verifies_recognition_but_never_authorizes_messages(self):
        self.valid_face();self.log.content[-1].content="Soy Elena"
        data=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data
        self.assertTrue(data["identity_verified"]);self.assertEqual(data["identity_status"],"recognized")
        self.assertFalse(data["private_information_authorized"])
        self.assertEqual(data["recognized_name"],"Elena")

    async def test_recognition_works_for_known_face_without_resident_profile(self):
        self.valid_face();self.api.profiles=[];self.log.content[-1].content="Soy Elena"
        self.assertTrue((await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data["identity_verified"])

    async def test_wrong_claim_and_stale_face_do_not_verify_identity(self):
        self.valid_face();self.log.content[-1].content="Soy Taylor"
        data=(await self.invoke("corroborate_identity",{"declared_name":"Taylor"})).data
        self.assertFalse(data["identity_verified"]);self.assertEqual(data["identity_status"],"conflicting")
        self.hass.states.async_set("sensor.face","Elena",{"detected_at":(self.now-timedelta(days=1)).isoformat(),
            "detection_id":"event-1","confidence":99,"recognition_threshold":.9})
        self.log.content.append(SimpleNamespace(role="user",content="Soy Elena"))
        self.assertFalse((await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data["identity_verified"])

    async def test_fresh_auxiliary_home_and_entrance_ble_are_corroboration_only(self):
        self.log.content[-1].content="Soy Elena"
        self.hass.states.async_set("sensor.record","home",{"is_home":True,
            "last_confirmed_at":self.now.isoformat(),"is_virtual_hold":False})
        self.hass.states.async_set("sensor.area","Test Zone")
        self.hass.states.async_set("sensor.last_seen",self.now.isoformat())
        result=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data
        self.assertEqual(result["identity_status"],"corroborated")
        self.assertFalse(result["identity_verified"]);self.assertFalse(result["private_information_authorized"])

    async def test_initial_recognition_with_same_track_never_renews_face_timestamp(self):
        self.valid_face()
        self.hass.states.async_set("sensor.entrance","attending",{
            "expires_at":self.now.timestamp()+60,"person_count":1,
            "group_status":"all_known","known_names":["Elena"]})
        await self.invoke("begin_visitor",{"first_user_turn":1,"name":"Elena"})
        late=self.now+timedelta(minutes=5)
        self.hass.states.async_set("sensor.spatial","person",{"active":True,"event_id":"event-1",
            "label":"person","zones":["test_zone"],"last_seen":late.isoformat()})
        self.hass.states.async_set("sensor.entrance","attending",{
            "expires_at":late.timestamp()+60,"person_count":1,
            "group_status":"all_known","known_names":["Elena"]})
        with patch("custom_components.doorbell_concierge_tools.api.datetime",wraps=datetime) as clock:
            clock.now.return_value=late
            data=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data
        self.assertEqual(data['identity_status'],'recognized_initial')
        self.assertTrue(data['tracking_continuity_supported'])
        self.assertFalse(data['current_face_verified'])
        self.assertFalse(data['identity_verified'])
        self.assertFalse(data['private_information_authorized'])
        self.assertEqual(data['initial_recognition']['observed_at_utc'],self.now.isoformat())
        self.assertEqual(data['visual_evidence']['age_seconds'],300)
        self.hass.states.async_set("sensor.spatial","person",{"active":True,"event_id":"different",
            "label":"person","zones":["test_zone"],"last_seen":late.isoformat()})
        with patch("custom_components.doorbell_concierge_tools.api.datetime",wraps=datetime) as clock:
            clock.now.return_value=late
            changed=(await self.invoke("corroborate_identity",{"declared_name":"Elena"})).data
        self.assertFalse(changed['tracking_continuity_supported'])
        self.assertNotEqual(changed['identity_status'],'recognized_initial')
