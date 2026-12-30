"""Readable message documents without rewriting native conversation text."""

import html
import re

TRANSCRIPT_HEADING = "\n\n## Conversación\n\n"


def literal_markdown(text: str) -> str:
    """Keep spoken text literal, including Markdown and HTML-like characters."""
    escaped = html.escape(text, quote=False)
    return re.sub(r"([\\`*_{}\[\]()#+.!|~\-])", r"\\\1", escaped)


def transcript_turn(role: str, text: str) -> str:
    """Quote one native turn with explicit line breaks, without clipping it."""
    label = "Visitante" if role == "user" else "Portero"
    lines = literal_markdown(text).split("\n")
    return "> **" + label + ":** " + "  \n> ".join(lines)


def message_header(*, conversation_id, segment_id, sender, summary, urgent,
                   identity, timestamp, time_zone, updated=False):
    """Keep machine markers intact but outside the human-readable document."""
    date_label = "Actualizado" if updated else "Guardado"
    return (
        "<!--\n[concierge_conversation_id=" + conversation_id + "]\n"
        "[concierge_visitor_segment=" + segment_id + "]\n"
        "[concierge_message_format=markdown-v1]\n-->\n\n"
        "**Remitente:** " + literal_markdown(sender) + "  \n"
        "**" + date_label + ":** " + timestamp.strftime("%d/%m/%Y, %H:%M:%S")
        + " — " + literal_markdown(time_zone) + "  \n"
        "**Urgencia:** " + ("Sí" if urgent else "No") + "  \n"
        "**Identidad:** " + identity
        + "\n\n## Resumen\n\n" + html.escape(summary, quote=False)
        + TRANSCRIPT_HEADING
    )
