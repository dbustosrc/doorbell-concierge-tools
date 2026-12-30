"""Synchronize saved native transcript segments without retaining chat history."""

from dataclasses import dataclass
import hashlib
import weakref

from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .message_format import transcript_heading
from .visitors import active_visitor, native_results, segment_transcript, user_turns, visitor_segments


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass
class SavedReceipt:
    uid: str
    description_digest: str
    title_digest: str
    transcript_digest: str
    through_user_turn: int
    prefix_length: int
    language: str


class ConversationLifecycle:
    """Weak references expire with Core; no new store or context extension."""

    def __init__(self, api):
        self.api = api
        self._logs = {}
        self._receipts = {}

    def remember(self, log):
        cid = log.conversation_id
        if cid in self._logs and self._logs[cid]() is log:
            return

        def released(ref):
            if self._logs.get(cid) is ref:
                self._logs.pop(cid, None)
                self._receipts.pop(cid, None)

        self._logs[cid] = weakref.ref(log, released)
        self._receipts[cid] = {}

    def saved(self, log, segment, item, transcript, language="es"):
        self.remember(log)
        self._receipts[log.conversation_id][segment["visitor_segment_id"]] = SavedReceipt(
            item["uid"], digest(item["description"]), digest(item["summary"]),
            digest(transcript), len(user_turns(log)), len(item["description"])-len(transcript), language)

    def saved_through(self, log, segment_id):
        receipt = self._receipts.get(log.conversation_id, {}).get(segment_id)
        return receipt.through_user_turn if receipt else 0

    def close_requested(self, log):
        segment = active_visitor(log, self.api.agent)
        last = log.content[-1] if log.content else None
        if (not segment or getattr(last, "role", None) != "assistant"
                or getattr(last, "agent_id", None) != self.api.agent
                or not getattr(last, "content", None)):
            return False
        ordinal = len(user_turns(log))
        return any(data.get("close_requested") is True
            and data.get("conversation_id") == log.conversation_id
            and data.get("visitor_segment_id") == segment["visitor_segment_id"]
            and data.get("user_turn") == ordinal
            for data in native_results(log, DOMAIN + "__request_conversation_end", self.api.agent))

    async def finalize_turn(self, cid, call):
        ref = self._logs.get(cid)
        log = ref() if ref is not None else None
        if log is None or log.hass is not self.api.hass or log.conversation_id != cid:
            return {"available": False, "close_requested": False, "reason": "native_chat_expired_or_unknown"}
        if log.turn_active:
            return {"available": False, "close_requested": False, "reason": "native_turn_still_active"}
        result = {"available": True, "close_requested": self.close_requested(log),
            "user_turn": len(user_turns(log)), "updated_segments": 0,
            "owner_modified": 0, "completed_or_removed": 0}
        segments = visitor_segments(log, self.api.agent)
        receipts = self._receipts.get(cid, {})
        pending = []
        for segment in segments:
            receipt = receipts.get(segment["visitor_segment_id"])
            if receipt is None:
                continue  # A transcript sync never creates an unsolicited message.
            transcript = segment_transcript(log, segment, self.api.agent, receipt.language)
            if digest(transcript) != receipt.transcript_digest:
                pending.append((segment, receipt, transcript))
        if not pending:
            return result
        async with self.api.lock:
            items = await self.api.items(call)
            for segment, receipt, transcript in pending:
                if digest(transcript) == receipt.transcript_digest:
                    continue  # Another finalization may have completed under the lock.
                marker = "[concierge_visitor_segment=" + segment["visitor_segment_id"] + "]"
                item = self.api.matching(items, marker)
                if item is None or item.get("status") == "completed":
                    result["completed_or_removed"] += 1
                    continue
                if (item.get("uid") != receipt.uid
                        or digest(item.get("description", "")) != receipt.description_digest
                        or digest(item.get("summary", "")) != receipt.title_digest):
                    result["owner_modified"] += 1
                    continue
                header = item["description"][:receipt.prefix_length]
                if not header.endswith(transcript_heading(receipt.language)):
                    raise HomeAssistantError("The verified message has no native transcript section")
                description = header + transcript
                await self.api.hass.services.async_call("todo", "update_item", {
                    "entity_id": self.api.todo, "item": receipt.uid,
                    "description": description,
                }, blocking=True, context=call.context)
                verified_items = await self.api.items(call)
                verified = self.api.matching(verified_items, marker)
                if (verified is None or verified.get("uid") != receipt.uid
                        or verified.get("description") != description
                        or verified.get("summary") != item["summary"]):
                    raise HomeAssistantError("Final native transcript update could not be verified")
                later = [s["first_user_turn"] for s in segments
                    if s["first_user_turn"] > segment["first_user_turn"]]
                receipt.through_user_turn = min(later)-1 if later else len(user_turns(log))
                receipt.description_digest = digest(description)
                receipt.transcript_digest = digest(transcript)
                result["updated_segments"] += 1
                items = verified_items
        return result
