"""Configuration of the independent, restricted concierge tool set."""

DOMAIN = "doorbell_concierge_tools"
NAME = "Doorbell Concierge Tools"
CONF_AGENT = "conversation_agent"
CONF_TODO = "todo_entity"
CONTEXT_ENTITIES = {
    "visit_sensor": "sensor",
    "zone_presence": "binary_sensor",
    "camera_health": "sensor",
    "apollo_online": "binary_sensor",
    "ble_presence": "binary_sensor",
    "radar_moving": "binary_sensor",
    "radar_still": "binary_sensor",
    "face_evidence": "sensor",
    "spatial_target": "sensor",
    "person_count": "sensor",
    "detection_health": "sensor",
    "radar_distance": "sensor",
    "visitor_button": "binary_sensor",
    "access_activity": "event",
    "entrance_contact": "binary_sensor",
    "entrance_camera": "camera",
    "person_image": "image",
}

# Observation freshness, never a grant of authority. Stable binary states retain
# their original timestamps; they are not falsely labelled recently detected.
DEFAULT_EVIDENCE_MAX_AGE = 120
CONF_PROFILES = "identity_profiles"
CONF_VISION = "vision_task"
CONF_TOOL_INSTRUCTIONS = "tool_instructions"
CONF_VISION_INSTRUCTIONS = "vision_instructions"
CONF_FRIGATE_ZONE = "frigate_zone"
CONF_EVIDENCE_MAX_AGE = "evidence_max_age_seconds"
CONF_VISION_TIMEOUT = "vision_timeout_seconds"
CONF_MESSAGE_LANGUAGE = "message_language"
