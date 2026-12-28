# Doorbell Concierge Tools

A dedicated Home Assistant AI tool set for an entrance conversation agent. It is independent of camera/audio integrations and creates no entities, scripts, helpers or microphone recordings.

Select **Doorbell Concierge Tools** in the AI tools of the configured conversation agent. Other agents are rejected even if they select the API. Device control and the administrative Home Assistant tool set are not required.

## Tools

- **Save current visitor message:** create or update the current native conversation's message in one configured To-Do list. Saves the complete supplied summary, sender, urgency and the native user/assistant transcript available at the time of the call. The model cannot supply a target entity, another conversation ID, an item UID or a transcript. Writes are verified by reading the result back; failures are not reported as success.
- **Check current message status:** check only the current conversation's saved item. It does not list other visits.
- **Read entrance context:** a read-only, explicitly configured snapshot of outdoor person presence, current facial classification, camera health and anonymous BLE/radar context. Expired visit identity is not returned as confirmed identity. Radar and BLE are auxiliary signals, not proof of outdoor presence or identity. No arbitrary state, template or resident-location query is provided.

No delete, completion, device control, notification or administrative tools are included. Completed messages remain under the owner's control. Conversation IDs and memory expiration remain managed by Home Assistant. Repeated saves in the same retained conversation update the same item; an expired/new conversation creates a new message.

## Installation

Requires Home Assistant 2026.12 or later and an existing conversation agent and To-Do list supporting creation, update and descriptions. Add this repository as a custom integration in Marketplace, install the release, and add **Doorbell Concierge Tools** under Devices & services. Select the authorized conversation entity, the destination To-Do list and optional entrance sensors. Then select only this AI tool set in that conversation agent's options.

The visitor policy belongs in the conversation agent's instructions. Audio session, silence and device orchestration belong in automations and the audio integration. This integration owns the bounded tool API and message persistence only.

## Privacy and limits

Messages and transcripts are stored in the configured To-Do integration and may also appear in Home Assistant conversation traces, backups or Recorder. Transcript collection excludes system prompts, tool arguments and tool results. It includes text retained in the native conversation at the save call, not a verbatim recording of the microphone or a subsequent save confirmation. No editorial character or turn clipping is applied. Model context and generation limits still apply.

The implementation uses Home Assistant's native LLM API registration, context-local chat log and To-Do services. Access to the active chat log is isolated in the tool provider and covered by native-version tests; no Core internals are modified. Authorization is enforced for discovery and every invocation, not merely by prompting the model.
