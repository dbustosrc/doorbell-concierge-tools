# Doorbell Concierge Tools

`request_conversation_end` explicitly requests closing the current visitor turn. It
does not stop audio: the caller waits for the native response to finish and then
uses the admin-only `doorbell_concierge_tools.finalize_turn` action. That action
returns closing status and updates only transcript sections of already saved
messages. It does not create tasks, regenerate summaries or disclose contents.
Owner-edited and completed items are preserved. References to native chat logs
are weak, so the native context lifetime is not extended.

Recognition results distinguish `current_face_verified` from initial recognition
with `tracking_continuity_supported`. The latter retains the original timestamp
and never grants authentication, message disclosure or access permissions.

The first `get_entrance_context` call in native user turn 1 also selects the initial
visitor segment. Later visitors still require `begin_visitor`; a corrected name keeps
the original first turn. Message boundaries are native tool results, never visitor text.

An optional `entrance_contact` reads a physical door contact (`open`, `closed`, or
`unknown`) without operating it. Identity corroboration uses only configured sources;
an unknown observation time is reported as unknown, not inferred from state updates.

`inspect_entrance_scene` accepts a focused `question` and returns structured visual
`answer` and `uncertainty` through the native AI Task service. It does not identify
people or establish permissions. Successful message writes return a receipt without
repeating their full summary; summaries and native transcript segments remain stored
in the configured To-Do list without an editorial length cap.

A dedicated Home Assistant AI tool set for an entrance conversation agent. It is independent of camera/audio integrations and creates no entities, scripts, helpers or microphone recordings.

Select **Doorbell Concierge Tools** in the AI tools of the configured conversation agent. Other agents are rejected even if they select the API. Device control and the administrative Home Assistant tool set are not required.

## Tools

- **Select current visitor:** mark the first native user turn of a visitor before responding or saving. A new interlocutor creates another segment; correcting the same person's name retains their first turn. Boundaries live only in native tool results, without helpers or additional stores. Closed visitors cannot be reopened or overlap saved segments.
- **Save current visitor message:** create or update only the selected visitor's item in one configured To-Do list. Saves the complete supplied summary, sender, urgency and native user/assistant text from that visitor's first turn to the save call. The model cannot supply a target entity, another conversation ID, an item UID or a transcript. Writes are verified by reading the result back; failures are not reported as success. The model must summarize only that visitor's segment, not earlier speakers.
- **Check current message status:** check persistence of the selected visitor's item, without returning its summary, transcript or UID. It does not list other visits.
- **Read entrance context:** a read-only, explicitly configured snapshot of outdoor person presence, current facial classification, camera health and anonymous BLE/radar context. Expired visit identity is not returned as confirmed identity. Radar and BLE are auxiliary signals, not proof of outdoor presence or identity. No arbitrary state, template or resident-location query is provided.
- **Corroborate declared identity:** consult only the configured profile matching a name in the current user turn. Returns bounded Presence Engine, person/phone and Bermuda evidence with provenance and uncertainty; no GPS coordinates, precise rooms or resident roster. A matching device never identifies the speaker or authorizes private information.
- **Inspect entrance scene:** describe the configured camera or latest Frigate person image through an existing vision-capable native AI Task. The conversation provider receives textual tool results, so a bare image URL would not provide vision. Image description does not identify people, verify capture time or establish current-event correlation. No image URL/token is returned to the model.

Entrance evidence prefers zone person count including stationary people, enriched face MQTT evidence, the spatial tracked event and detection health. Scores expressed as fractions or percentages are normalized independently. A named greeting requires an observation within the configured evidence age, matching active event IDs, a single person in the configured entrance zone, sufficient score and healthy detection. The default age is 120 seconds; it is an evidence ceiling, not an authorization timeout. State update/report times are explicitly distinct from observation times. Frigate-derived signals are not independent votes; radar distance is suppressed without a valid target. Access issuance and delivery events are not successful unlocks.

Use **Reconfigure** to select the fixed sources and an optional existing vision AI Task. `identity_profiles` is a list of objects containing unique `aliases` and optional `presence_record`, `person`, `phone_tracker`, `bermuda_area`, `bermuda_last_seen`, and `entrance_area` fields. Entity IDs must already exist and match the allowed domains. Tool callers cannot choose source entities. No identity evidence, including combined evidence, grants access or permission to disclose messages. A separate authenticated owner-management flow remains necessary.

No delete, completion, device control, notification or administrative tools are included. Completed messages remain under the owner's control. Conversation IDs and memory expiration remain managed by Home Assistant. Repeated saves for the same selected visitor update the same item; another visitor, even with the same declared name, receives another item. Existing historical conversation-wide items are left unchanged.

`identity_verified` means current visitor recognition for personal greeting, not authenticated authority. A current unique Frigate face correlated to the active entrance event can produce this result; auxiliary devices alone cannot. `identity_status` distinguishes recognized, corroborated, unconfirmed and conflicting evidence. Message disclosure remains unavailable even to a recognized owner.

## Private instructions and settings

Use **Configure** to edit tool instructions, vision instructions, the exact Frigate zone, evidence age and vision timeout in seconds, and message language (`auto`, `es` or `en`). The automatic message language follows the conversation language, then Home Assistant; unsupported message translations use English. The configured prompts are used as written. Keep the conversation agent's personality and household policy in its own instructions to avoid duplicating them here.

Prompts have no editorial length cap. Time budgets must be positive and finite, with no arbitrary upper limit. Configure each identity profile's `entrance_area` when using Bermuda: an omitted area is unknown, not an implicit room match. English/Spanish labels apply to new message documents; finalization retains the language chosen at save time. Saved text and historical items are not reformatted when options change.

Options are stored in Home Assistant's native configuration, not in published Python. The product includes generic editable defaults, never real resident profiles. Source selection remains under **Reconfigure**; behavioral settings use the native options flow and reload. Changes should be made while attention is idle and apply to new conversations. Editing instructions does not remove code-enforced agent authorization, destination restrictions or visitor boundaries.

The one-time migration from releases through 0.6 preserves their fixed zone, language and optional profile-area fallback as explicit local configuration. Only migration code knows the old defaults; new installations and runtime evidence checks never assume that zone. Existing custom options take precedence. No model or conversation-agent settings, audio, automations, scripts, helpers or historical messages are changed by migration.

Public examples and tests use synthetic data. Current attribution uses the public account identity. This release does not rewrite or remove earlier commits, tags or releases; publishing a sanitized current tree does not erase previously published data.

## Installation

Requires Home Assistant 2026.12 or later and an existing conversation agent and To-Do list supporting creation, update and descriptions. Add this repository as a custom integration in Marketplace, install the release, and add **Doorbell Concierge Tools** under Devices & services. Select the authorized conversation entity, the destination To-Do list and optional entrance sensors. Then select only this AI tool set in that conversation agent's options.

The visitor policy belongs in the conversation agent's instructions. Audio session, silence and device orchestration belong in automations and the audio integration. This integration owns the bounded tool API and message persistence only.

## Privacy and limits

Messages and transcripts are stored in the configured To-Do integration and may also appear in Home Assistant conversation traces, backups or Recorder. Descriptions use Markdown for visitor metadata, summaries and separated speaker turns; native transcript text is escaped to remain literal. Technical correlation markers are preserved in comments. Titles use the sender and an optional `subject`, defaulting to "Recado" for older callers, instead of repeating the summary. Dates use Home Assistant's configured time zone; recognition labels describe initial evidence, not current authentication.

Transcript collection excludes system prompts, tool arguments and tool results. Saving copies the text retained in the native conversation; the administrative turn finalizer completes already-saved segments after subsequent replies, including save confirmations. It does not create unsolicited messages, rewrite summaries or update completed, deleted or owner-edited items. No editorial character or turn clipping is applied. Model context and generation limits still apply. Existing historical items are not automatically reformatted.

The implementation uses Home Assistant's native LLM API registration, context-local chat log and To-Do services. Access to the active chat log is isolated in the tool provider and covered by native-version tests; no Core internals are modified. Authorization is enforced for discovery and every invocation, not merely by prompting the model.
