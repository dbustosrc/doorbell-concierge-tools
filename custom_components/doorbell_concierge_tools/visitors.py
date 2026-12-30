"""Visitor boundaries retained only as native conversation tool results."""

from homeassistant.components.conversation.chat_log import current_chat_log
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .message_format import transcript_turn

VISITOR_TOOL = DOMAIN + "__begin_visitor"


def user_turns(log):
    return [m for m in log.content if getattr(m, "role", "") == "user"]


def native_results(log, tool_name, agent):
    """Only native results from this agent count, never visitor/assistant text."""
    for message in log.content:
        if (getattr(message, "role", "") != "tool_result"
                or getattr(message, "agent_id", None) != agent
                or getattr(message, "tool_name", None) != tool_name):
            continue
        result = getattr(message, "result", None)
        if result is not None and not result.error and isinstance(result.data, dict):
            yield result.data


def active_visitor(log, agent):
    segments = visitor_segments(log, agent)
    return segments[-1] if segments else None


def visitor_segments(log, agent):
    segments = {}
    # Preserve native message order. Only the first context call may initialize
    # a segment; later visitors still require an explicit begin_visitor result.
    for message in log.content:
        if (getattr(message, "role", "") != "tool_result"
                or getattr(message, "agent_id", None) != agent):
            continue
        result = getattr(message, "result", None)
        if result is None or result.error or not isinstance(result.data, dict):
            continue
        tool = getattr(message, "tool_name", None)
        if tool == VISITOR_TOOL:
            data = result.data
        elif tool == DOMAIN + "__get_entrance_context":
            data = result.data.get("initial_visitor_selection", {})
        else:
            continue
        if data.get("visitor_selected") and data.get("conversation_id") == log.conversation_id:
            segments[data["visitor_segment_id"]] = data
    return sorted(segments.values(), key=lambda s:s["first_user_turn"])


def speaker_context(log, agent):
    selected = active_visitor(log, agent)
    return {"current_user_turn": len(user_turns(log)), "visitor_selected": selected is not None,
        **({"first_user_turn": selected["first_user_turn"], "name": selected["name"]} if selected else {})}


def select_visitor(log, agent, first_user_turn, name, recognition=None):
    """Open a new segment or rename the current one; never reopen a prior visitor."""
    turns = user_turns(log)
    if first_user_turn > len(turns):
        raise HomeAssistantError("The visitor must start at an existing native user turn")
    previous = active_visitor(log, agent)
    if previous and first_user_turn < previous["first_user_turn"]:
        raise HomeAssistantError("A previous visitor cannot be reopened")
    if previous and first_user_turn > previous["first_user_turn"]:
        saved_turns = [d.get("through_user_turn", 0) for d in native_results(log, DOMAIN + "__save_message", agent)
            if d.get("visitor_segment_id") == previous["visitor_segment_id"] and d.get("saved")]
        if saved_turns and first_user_turn <= max(saved_turns):
            raise HomeAssistantError("A new visitor cannot overlap an already saved transcript")
    previous_recognition = previous.get("initial_recognition") if previous and first_user_turn == previous["first_user_turn"] else None
    return {"visitor_selected": True, "conversation_id": log.conversation_id,
        "visitor_segment_id": str(log.conversation_id) + ":" + str(first_user_turn),
        "first_user_turn": first_user_turn, "name": name,
        "new_visitor": previous is None or first_user_turn != previous["first_user_turn"],
        "initial_recognition": previous_recognition or recognition,
        "instruction": "Use only this visitor's native segment for the message. Do not include prior visitors.",
        "private_information_authorized": False}


def segment_transcript(log, segment, agent=None, language="es"):
    """Copy native text from the selected visitor's first turn to this call."""
    ordinal = 0
    lines = []
    later = [s["first_user_turn"] for s in visitor_segments(log, agent)
        if s["first_user_turn"] > segment["first_user_turn"]] if agent else []
    end_before = min(later) if later else None
    for message in log.content:
        role = getattr(message, "role", "")
        if role == "user":
            ordinal += 1
        if end_before is not None and ordinal >= end_before:
            break
        text = getattr(message, "content", None)
        if (ordinal >= segment["first_user_turn"] and role in ("user", "assistant")
                and isinstance(text, str) and text.strip()):
            lines.append(transcript_turn(role, text, language))
    return "\n\n".join(lines)
