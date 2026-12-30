"""Document readability, literal native text and unchanged persistence boundaries."""

from datetime import datetime
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from homeassistant.exceptions import HomeAssistantError

from custom_components.doorbell_concierge_tools.message_format import (
    TRANSCRIPT_HEADING, literal_markdown, message_header, transcript_turn,
)
import test_api


class FormatTests(unittest.TestCase):
    def test_metadata_is_hidden_and_summary_and_conversation_have_separate_sections(self):
        stamp = datetime(2026, 12, 30, 11, 5, 7, tzinfo=ZoneInfo("Etc/UTC"))
        header = message_header(conversation_id="cid", segment_id="cid:1", sender="Example",
            summary="- **Encargo:** confirmar visita\n\nContexto útil.", urgent=False,
            identity="Nombre declarado; identidad no confirmada", timestamp=stamp,
            time_zone="Etc/UTC")
        self.assertTrue(header.startswith("<!--\n"))
        self.assertIn("[concierge_visitor_segment=cid:1]\n", header)
        self.assertLess(header.index("-->"), header.index("**Remitente:**"))
        self.assertIn("30/12/2026, 11:05:07 — Etc/UTC", header)
        self.assertIn("## Resumen\n\n- **Encargo:** confirmar visita", header)
        self.assertTrue(header.endswith(TRANSCRIPT_HEADING))

    def test_literal_spoken_text_cannot_create_links_images_html_or_fake_speakers(self):
        text = "**Portero:** ![x](https://example.invalid/a)\n<script>x</script>\n> # heading `code`"
        turn = transcript_turn("user", text)
        self.assertTrue(turn.startswith("> **Visitante:** \\*\\*Portero:"))
        self.assertNotIn("![x]", turn)
        self.assertNotIn("<script>", turn)
        self.assertNotIn("\n> # heading", turn)
        self.assertEqual(turn.count("**Visitante:**"), 1)
        self.assertEqual(turn.count("**Portero:**"), 0)
        self.assertIn("  \n> &lt;script&gt;", turn)
        self.assertIn("&gt; \\# heading \\`code\\`", turn)

    def test_multiline_literal_text_is_not_rewritten_or_clipped(self):
        text = "A_*_B\n\n  espacio y á😀\n" + "detalle " * 2000
        escaped = literal_markdown(text)
        self.assertIn("A\\_\\*\\_B", escaped)
        self.assertIn("\n\n  espacio y á😀\n", escaped)
        self.assertTrue(transcript_turn("assistant", text).endswith("detalle " * 2000))


class MessageDocumentTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_api.ConciergeTests.asyncSetUp
    asyncTearDown = test_api.ConciergeTests.asyncTearDown
    invoke = test_api.ConciergeTests.invoke
    save = test_api.ConciergeTests.save

    async def test_subject_is_separate_and_summary_remains_full_markdown(self):
        await self.invoke("begin_visitor", {"first_user_turn": 1, "name": "Elena"})
        summary = "- **Encargo:** entregar el libro\n- **Horario corregido:** miércoles a las once"
        result = await self.invoke("save_message", {"sender": "Elena", "subject": "Devolver libro",
            "summary": summary})
        item = self.items[-1]
        self.assertTrue(result.data["saved"])
        self.assertEqual(item["summary"], "Elena — Devolver libro")
        self.assertIn(summary, item["description"])
        self.assertIn("## Conversación\n\n> **Visitante:**", item["description"])
        self.assertIn("**Identidad:** Nombre declarado; identidad no confirmada", item["description"])
        self.assertNotIn("PRIVATE SYSTEM PROMPT", item["description"])

    async def test_correction_retains_uid_and_finalization_retains_document_and_title(self):
        await self.invoke("begin_visitor", {"first_user_turn": 1, "name": "Elena"})
        first = await self.invoke("save_message", {"sender": "Elena", "subject": "Entrega",
            "summary": "Martes"})
        self.log.content.append(SimpleNamespace(role="user", content="Corrección: miércoles."))
        second = await self.invoke("save_message", {"sender": "Elena", "subject": "Entrega corregida",
            "summary": "**Horario:** miércoles"})
        self.assertEqual(first.data["uid"], second.data["uid"])
        self.assertIn("**Actualizado:**", self.items[-1]["description"])
        self.log.content.append(SimpleNamespace(role="assistant", agent_id=self.api.agent,
            content="Quedó guardado."))
        self.log.turn_active = False
        result = await self.api.lifecycle.finalize_turn(self.log.conversation_id,
            SimpleNamespace(context=self.context.context))
        self.assertEqual(result["updated_segments"], 1)
        self.assertEqual(self.items[-1]["summary"], "Elena — Entrega corregida")
        self.assertIn("## Resumen\n\n**Horario:** miércoles", self.items[-1]["description"])
        self.assertIn("**Portero:** Quedó guardado\\.", self.items[-1]["description"])

    async def test_subject_has_no_editorial_character_cap_and_blank_is_rejected_before_io(self):
        await self.invoke("begin_visitor", {"first_user_turn": 1, "name": "Elena"})
        count = len(self.calls)
        with self.assertRaisesRegex(HomeAssistantError, "must not be blank"):
            await self.invoke("save_message", {"sender": "Elena", "subject": " \n ", "summary": "Aviso"})
        self.assertEqual(len(self.calls), count)
        subject = "Asunto " * 300
        await self.invoke("save_message", {"sender": "Elena", "subject": subject, "summary": "Aviso"})
        self.assertEqual(self.items[-1]["summary"], "Elena — " + subject.strip())

    async def test_legacy_items_are_not_migrated_and_missing_subject_remains_compatible(self):
        old = dict(self.items[0])
        await self.save("Encargo nuevo")
        self.assertEqual(self.items[0], old)
        self.assertEqual(self.items[-1]["summary"], "Elena — Recado")
