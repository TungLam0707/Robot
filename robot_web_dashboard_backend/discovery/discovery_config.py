
"""
Robot Discovery Protocol Configuration.

Shared protocol definitions for Windows Robot Server
and Raspberry Pi.
"""
from pathlib import Path

# Protocol version
PROTOCOL_VERSION = 1

# Discovery network
DISCOVERY_PORT = 37020
DISCOVERY_BROADCAST_ADDRESS = "255.255.255.255"
DISCOVERY_TIMEOUT = 1.0

# Current network mode
NETWORK_MODE = "LOCAL_LAN_RJ45"

# Windows Robot Server identity
SERVER_ID = "robot-server-primary"
SERVER_TYPE = "server"

# Raspberry Pi identity
ROBOT_ID = "robot-pi2"
ROBOT_TYPE = "robot"

# Windows services
SERVER_SERVICES = {
    "api": 8001,
    "dashboard": 8090,
    "rtsp": 8554,
    "hls": 8888,
    "webrtc": 8889,
}

# Discovery intervals (seconds)
DISCOVERY_INTERVAL = 3.0
HEARTBEAT_INTERVAL = 5.0

# Device registry
DEVICE_TIMEOUT = 20.0

# Shared Discovery state file
BASE_DIR = Path(__file__).resolve().parent.parent

DISCOVERY_STATE_FILE = (
    BASE_DIR / "config" / "discovery_state.json"
)