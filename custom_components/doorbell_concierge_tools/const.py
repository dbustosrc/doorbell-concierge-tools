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
}
