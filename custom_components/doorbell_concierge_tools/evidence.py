"""Bounded sensor evidence with explicit provenance and no permission grants."""

from datetime import datetime, timezone
import math
import re
import unicodedata

from .const import DEFAULT_EVIDENCE_MAX_AGE


def normalized_name(value):
    """Match only configured aliases, ignoring case, accents and spacing."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", plain).split())


def timestamp(value):
    """Return a UTC timestamp; malformed, naive and nonfinite values are unknown."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc) if math.isfinite(value) else None
        except (ValueError, OverflowError, OSError):
            return None
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return value.astimezone(timezone.utc) if value.tzinfo else None
        except ValueError:
            return None
    return None


def observation(value, now, max_age=DEFAULT_EVIDENCE_MAX_AGE):
    when = timestamp(value)
    age = (now - when).total_seconds() if when else None
    return {"observed_at_utc": when.isoformat() if when else None,
        "age_seconds": round(age, 3) if age is not None else None,
        "fresh": age is not None and 0 <= age <= max_age}


def probability(value):
    """Normalize this installation's fraction/percentage score conventions."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value / 100 if 1 < value <= 100 else value if 0 <= value <= 1 else None


def read_state(hass, entity_id):
    state = hass.states.get(entity_id) if entity_id else None
    available = state is not None and state.state not in ("unknown", "unavailable")
    info = {"available": available, "state": state.state if available else "unknown"}
    if state:
        info.update(source_entity=entity_id, last_updated_utc=state.last_updated.isoformat(),
            last_reported_utc=state.last_reported.isoformat())
    return state, info


def entrance_context(hass, entities, now, *, zone="", max_age=DEFAULT_EVIDENCE_MAX_AGE):
    result = {"observed_at_utc": now.isoformat(), "evidence_max_age_seconds": max_age}
    states = {}
    for key, entity_id in entities.items():
        state, info = read_state(hass, entity_id)
        states[key] = state
        attrs = state.attributes if state else {}
        if key == "visit_sensor" and info["available"]:
            expiry = timestamp(attrs.get("expires_at"))
            fresh = expiry is not None and expiry > now
            names = attrs.get("known_names", []) if fresh else []
            info.update(fresh=fresh, person_count=attrs.get("person_count") if fresh else None,
                group_status=attrs.get("group_status", "unknown") if fresh else "unknown",
                known_names=[n for n in names if isinstance(n, str)] if isinstance(names, list) else [],
                identity_revised=bool(attrs.get("identity_revised", False)),
                frigate_health=attrs.get("frigate_health", "unknown"),
                visit_reason=attrs.get("visit_reason", "unknown"))
        elif key == "face_evidence":
            # The name itself is only released below after event/presence checks.
            info["state"] = "available" if info["available"] else "unknown"
            info.update(observation(attrs.get("detected_at") or attrs.get("last_seen"), now, max_age))
            for name in ["detection_id", "zones", "entered_zones", "current_zones",
                         "recognized_at", "recognition_source", "recognition_attempt"]:
                if name in attrs:
                    info[name] = attrs[name]
            info.update(source_group="frigate", confidence=probability(attrs.get("confidence")),
                recognition_threshold=probability(attrs.get("recognition_threshold")))
        elif key == "spatial_target":
            for name in ["active", "event_id", "camera", "label", "zones", "stationary", "confidence"]:
                if name in attrs:
                    info[name] = attrs[name]
            info.update(observation(attrs.get("last_seen"), now, max_age), source_group="frigate",
                in_configured_zone=bool(zone and isinstance(attrs.get("zones"), list)
                    and zone in attrs["zones"]))
        elif key == "access_activity":
            # Never expose the access roster, PINs or unconfirmed issuance events.
            info.update(observation(attrs.get("occurred_at"), now, max_age),
                event_type=attrs.get("event_type"),
                confirmed_access=attrs.get("event_type") in ("passkey_unlock_confirmed", "keypad_unlock"))
            if info["confirmed_access"] and info["fresh"]:
                info["person_entity_id"] = attrs.get("person_entity_id")
            info["authorizes_current_speaker"] = False
        elif key == "entrance_contact":
            info.update(position={"on": "open", "off": "closed"}.get(info["state"], "unknown"),
                source_group="physical_contact", grants_access=False)
        elif key == "radar_distance":
            valid = any(result.get(k, {}).get("state") == "on" for k in ["radar_moving", "radar_still"])
            info.update(valid_target=valid, unit=attrs.get("unit_of_measurement"), source_group="apollo_radar")
            if not valid:
                info["state"] = "unknown"
        elif key in ("person_image", "entrance_camera"):
            info["state"] = "available" if info["available"] else "unknown"
            info.update(source_group="frigate", image_is_identity_proof=False)
        result[key] = info
    face = result.get("face_evidence", {})
    spatial = result.get("spatial_target", {})
    count = result.get("person_count", {}).get("state")
    same_event = bool(face.get("detection_id") and face.get("detection_id") == spatial.get("event_id"))
    zones = spatial.get("zones", [])
    good_score = (face.get("confidence") is not None and face.get("recognition_threshold") is not None
        and face["confidence"] >= face["recognition_threshold"])
    health = result.get("detection_health", {}).get("state")
    unique = bool(face.get("fresh") and spatial.get("fresh") and spatial.get("active") is True
        and spatial.get("label") == "person" and isinstance(zones, list) and spatial.get("in_configured_zone")
        and same_event and good_score and count in ("1", "1.0")
        and result.get("zone_presence", {}).get("state") == "on"
        and health in ("online", "ok", "healthy", "on"))
    raw_face = states.get("face_evidence")
    name = raw_face.state if raw_face and unique else None
    if name and name.casefold() in ("unknown", "unavailable", "none", "desconocido", "unrecognized", "null", "person"):
        name = None
    visit = result.get("visit_sensor", {})
    if visit.get("fresh") and (visit.get("person_count") != 1 or visit.get("group_status") != "all_known"
            or visit.get("known_names") != [name]):
        name = None
    face.update(same_active_event=same_event, name_for_greeting=name,
        unique_current_visual_match=bool(name), authorizes_private_information=False)
    if "face_evidence" in result:
        result["face_evidence"] = face
    result["interpretation"] = {"zone_presence_is_primary": True, "ble_is_anonymous": True,
        "ble_and_radar_do_not_establish_outdoor_presence": True,
        "presence_is_not_identity": True, "identity_is_not_authorization": True,
        "frigate_face_spatial_and_visit_are_not_independent": True,
        "last_updated_or_last_reported_is_not_detection_time": True,
        "private_information_authorized": False}
    return result


def initial_recognition(context):
    """A trusted observation, never a renewed timestamp or permission grant."""
    face = context.get("face_evidence", {})
    if not face.get("unique_current_visual_match"):
        return None
    return {"recognized_name": face["name_for_greeting"],
        "observed_at_utc": face.get("observed_at_utc"),
        "detection_id": face.get("detection_id"), "confidence": face.get("confidence"),
        "verification_scope": "visitor_recognition_only", "private_information_authorized": False}


def recognition_continuity(context, segment):
    proof = (segment or {}).get("initial_recognition") or {}
    face = context.get("face_evidence", {})
    spatial = context.get("spatial_target", {})
    visit = context.get("visit_sensor", {})
    names = visit.get("known_names", [])
    zones = spatial.get("zones", [])
    name = proof.get("recognized_name")
    supported = bool(name and proof.get("detection_id")
        and proof["detection_id"] == spatial.get("event_id")
        and spatial.get("fresh") and spatial.get("active") is True
        and spatial.get("label") == "person" and isinstance(zones, list) and spatial.get("in_configured_zone")
        and context.get("person_count", {}).get("state") in ("1", "1.0")
        and context.get("zone_presence", {}).get("state") == "on"
        and context.get("detection_health", {}).get("state") in ("online", "ok", "healthy", "on")
        and visit.get("fresh") and visit.get("person_count") == 1
        and visit.get("group_status") == "all_known" and not visit.get("identity_revised")
        and len(names) == 1 and normalized_name(names[0]) == normalized_name(name)
        and (not face.get("name_for_greeting")
            or normalized_name(face["name_for_greeting"]) == normalized_name(name)))
    return {"initial_recognition": proof or None,
        "current_visual_match": bool(face.get("unique_current_visual_match")),
        "tracking_continuity_supported": supported, "private_information_authorized": False}
