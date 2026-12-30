"""Readable message documents without rewriting native conversation text."""

import html
import re

LABELS = {
    "es": {"visitor": "Visitante", "assistant": "Portero", "sender": "Remitente",
        "saved": "Guardado", "updated": "Actualizado", "urgency": "Urgencia",
        "yes": "Sí", "no": "No", "identity": "Identidad", "summary": "Resumen",
        "conversation": "Conversación", "recognized": "Reconocimiento facial al inicio de la visita",
        "declared": "Nombre declarado; identidad no confirmada"},
    "en": {"visitor": "Visitor", "assistant": "Concierge", "sender": "Sender",
        "saved": "Saved", "updated": "Updated", "urgency": "Urgency",
        "yes": "Yes", "no": "No", "identity": "Identity", "summary": "Summary",
        "conversation": "Conversation", "recognized": "Facial recognition at the start of the visit",
        "declared": "Declared name; identity not confirmed"},
}


def transcript_heading(language):
    return "\n\n## " + LABELS[language]["conversation"] + "\n\n"


TRANSCRIPT_HEADING = transcript_heading("es")


def literal_markdown(text: str) -> str:
    """Keep spoken text literal, including Markdown and HTML-like characters."""
    escaped = html.escape(text, quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+.!|~\-])", r"\\\1", escaped)


def transcript_turn(role: str, text: str, language="es") -> str:
    """Quote one native turn with explicit line breaks, without clipping it."""
    label = LABELS[language]["visitor" if role == "user" else "assistant"]
    lines = literal_markdown(text).split("\n")
    return "> **" + label + ":** " + "  \n> ".join(lines)


def message_header(*, conversation_id, segment_id, sender, summary, urgent,
                   timestamp, time_zone, recognized=False, updated=False, language="es"):
    """Keep machine markers intact but outside the human-readable document."""
    labels = LABELS[language]
    date_label = labels["updated" if updated else "saved"]
    return (
        "<!--\n[concierge_conversation_id=" + conversation_id + "]\n"
        "[concierge_visitor_segment=" + segment_id + "]\n"
        "[concierge_message_format=markdown-v1]\n-->\n\n"
        "**" + labels["sender"] + ":** " + literal_markdown(sender) + "  \n"
        "**" + date_label + ":** " + timestamp.strftime("%d/%m/%Y, %H:%M:%S")
        + " — " + literal_markdown(time_zone) + "  \n"
        "**" + labels["urgency"] + ":** " + labels["yes" if urgent else "no"] + "  \n"
        "**" + labels["identity"] + ":** " + labels["recognized" if recognized else "declared"]
        + "\n\n## " + labels["summary"] + "\n\n" + html.escape(summary, quote=False)
        + transcript_heading(language)
    )
