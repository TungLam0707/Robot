
"""
Robot Connection Manager.

Provides a unified interface for Windows services
to access discovered Raspberry Pi connection details.
"""

import time

from discovery.discovery_config import (
    ROBOT_ID,
    DEVICE_TIMEOUT,
)

from discovery.device_registry import device_registry


class ConnectionManager:
    def get_robot(self):
        """Return the latest Raspberry Pi information."""

        device = device_registry.get_device(ROBOT_ID)

        if device is None:
            return None

        return device

    def get_robot_ip(self):
        """Return Raspberry Pi IP if it is online."""

        device = self.get_robot()

        if device is None:
            return None

        if time.time() - device["last_seen"] > DEVICE_TIMEOUT:
            return None

        if device["status"] != "ONLINE":
            return None

        return device["ip_address"]

    def get_connection_status(self):
        """Return unified connection status."""

        device = self.get_robot()

        if device is None:
            return {
                "connected": False,
                "status": "DISCOVERING",
                "robot_ip": None,
                "network_mode": None,
            }

        online = (
            device["status"] == "ONLINE"
            and time.time() - device["last_seen"] <= DEVICE_TIMEOUT
        )

        return {
            "connected": online,
            "status": "ONLINE" if online else "OFFLINE",
            "robot_ip": device["ip_address"],
            "network_mode": device["network_mode"],
            "last_seen": device["last_seen"],
        }


# Shared connection manager
connection_manager = ConnectionManager()
