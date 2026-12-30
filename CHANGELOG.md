# Changelog

## 0.7.0

- Add native configuration for tool and vision instructions, the Frigate entrance zone, evidence age, vision timeout and message language. Instructions remain editable locally without changing product code.
- Migrate existing fixed behavior into explicit local options once, preserving sources, profiles, instructions and effective budgets. New installations require an explicit zone for facial evidence and no longer assume a Bermuda area.
- Support English and Spanish message documents, retaining each saved transcript's language during finalization. Native conversation language can be used automatically.
- Replace personal example data and geographic fixtures with synthetic values, and use account-based attribution. Previous Git history and release references are unchanged.

## 0.6.0

- Save readable Markdown descriptions with separated metadata, summaries and verbatim speaker turns. Keep technical correlation markers hidden in comments and show dates in the configured Home Assistant time zone.
- Accept an optional plain-text subject for readable task titles instead of duplicating the full summary. Older callers remain compatible and no editorial length limits are added.
- Keep turn finalization compatible with the new document format, preserving visitor boundaries, verified writes and owner edits. Existing historical messages are not migrated.

## 0.5.0

- Add explicit conversation-end requests scoped to the current native visitor turn, independent of reply punctuation and without controlling audio.
- Add an admin-only turn finalizer that completes existing native transcript segments, including assistant confirmations and final replies, without creating messages or rewriting summaries. Preserve completed items, owner edits and visitor boundaries; verify writes and keep original exceptions.
- Separate initial facial recognition, a current visual match and supported continuity of the same tracked visitor. Never renew observation timestamps or grant private-data permissions.
- Keep only weak references to native chat logs, respecting their existing lifetime without a new store or artificial text limits.

## 0.4.0

- Initialize the first visitor segment in the first entrance-context result, avoiding a redundant model round. Subsequent visitors and name corrections retain explicit native segment boundaries and existing persistence protections.
- Accept a focused visual question and request native structured AI Task output. Include an optional physical entrance contact and explicitly report unknown Bluetooth observation times.
- Reduce duplicated tool instructions and successful-save payloads. Full message summaries and native transcripts remain persisted without editorial length limits; errors retain their original details.

## 0.3.0

- Recognize a visitor when current, unique, event-correlated facial evidence matches their name, including known faces without a resident profile. Report auxiliary corroboration, uncertainty and conflicts separately. Recognition never authorizes message disclosure or access.
- Add native-conversation visitor segmentation. Each selected visitor owns a separate To-Do item and only their native transcript segment; name corrections retain the item while a new visitor starts a new one.
- Reject reopening prior visitors and overlapping saved segments. Message status returns persistence only, never stored message contents. No scripts, helpers or additional persistence stores are created.

## 0.2.0

- Add deduplicated Frigate face, spatial event, stationary-inclusive count and detection-health evidence with explicit timestamps, normalized scores and strict current-event correlation for named greetings.
- Add bounded declared-person corroboration from configured Presence Engine, person/phone and Bermuda sources. Preserve uncertainty, provenance and dependency groups; no signal grants private-data or access permissions.
- Add fixed-source scene inspection through an existing native AI Task, separately from facial recognition. No camera tokens, arbitrary URLs or snapshot storage are exposed.
- Add confirmed-access context, visitor-button intent, target-gated radar distance and supported native reconfiguration. Existing message persistence is unchanged.

## 0.1.0

- Add a dedicated conversation-agent-bound AI tool set for saving and verifying visitor messages in one fixed To-Do list.
- Preserve complete summaries and native conversation transcripts, verify writes and update the current message without duplicate items.
- Add an explicitly configured read-only entrance snapshot with identity freshness, camera availability and anonymous auxiliary BLE/radar context.
- Reject arbitrary targets, other agents and conversations, completed-item changes and ambiguous message matches. No scripts, helpers, audio recording or device-control tools are created.
