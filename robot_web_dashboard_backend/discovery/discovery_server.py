
"""
Robot Server Discovery Service.

Receives Raspberry Pi discovery requests,
registers devices and returns Windows Server information.
"""

import json
import socket
import threading
import time
from datetime import datetime, timezone

from discovery.discovery_config import (
    PROTOCOL_VERSION,
    DISCOVERY_PORT,
    SERVER_ID,
    SERVER_TYPE,
    ROBOT_ID,
    ROBOT_TYPE,
    SERVER_SERVICES,
    NETWORK_MODE,
    DEVICE_TIMEOUT,
)

from discovery.device_registry import device_registry


def create_response():
    """Create Windows Server discovery response."""

    return {
        "type": "robot_discovery_response",
        "protocol_version": PROTOCOL_VERSION,
        "device_id": SERVER_ID,
        "device_type": SERVER_TYPE,
        "network_mode": NETWORK_MODE,
        "services": SERVER_SERVICES,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }



def registry_monitor():
    """Refresh device status and report status changes."""

    previous_status = {}

    while True:
        devices = device_registry.get_all_devices()

        device_registry.refresh_status(DEVICE_TIMEOUT)

        updated_devices = device_registry.get_all_devices()

        for device_id, device in updated_devices.items():
            current_status = device["status"]
            old_status = previous_status.get(device_id)

            if old_status != current_status:
                print(
                    f"[Discovery] {device_id} "
                    f"status changed: {current_status}",
                    flush=True
                )

            previous_status[device_id] = current_status

        time.sleep(2)



def start_discovery_server():
    """Start Windows UDP Discovery Server."""

    server = socket.socket(
        socket.AF_INET,
        socket.SOCK_DGRAM
    )

    server.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1
    )

    server.bind(("", DISCOVERY_PORT))

    threading.Thread(
        target=registry_monitor,
        daemon=True
    ).start()

    print(
        f"[Discovery] Listening on UDP {DISCOVERY_PORT}",
        flush=True
    )

    while True:
        try:
            data, client_address = server.recvfrom(4096)

            try:
                request = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue

            if not isinstance(request, dict):
                continue

            if request.get("type") not in (
                "robot_discovery",
                "robot_heartbeat",
            ):
                continue

            if request.get("protocol_version") != PROTOCOL_VERSION:
                continue

            device_id = request.get("device_id")
            device_type = request.get("device_type")

            if device_id != ROBOT_ID:
                continue

            if device_type != ROBOT_TYPE:
                continue

            network_mode = request.get(
                "network_mode",
                NETWORK_MODE
            )

            device_registry.update_device(
                device_id=device_id,
                device_type=device_type,
                ip_address=client_address[0],
                network_mode=network_mode,
                services=request.get("services"),
                interface_name=request.get("interface"),
            )

            response = create_response()

            response["type"] = (
                "robot_discovery_response"
                if request.get("type") == "robot_discovery"
                else "robot_heartbeat_response"
            )

            response_data = json.dumps(response).encode("utf-8")

            server.sendto(
                response_data,
                client_address
            )

            print(
                f"[Discovery] {device_id} "
                f"at {client_address[0]} "
                f"({request.get('type')})",
                flush=True
            )

        except OSError as error:
            print(
                f"[Discovery] Socket error: {error}",
                flush=True
            )


if __name__ == "__main__":
    try:
        start_discovery_server()
    except KeyboardInterrupt:
        print("\n[Discovery] Server stopped.")
