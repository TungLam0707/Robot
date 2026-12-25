
"""
Robot Device Registry.

Stores discovered devices and their network interfaces
in a shared JSON state file.
"""

import json
import os
import threading
import time

from discovery.discovery_config import DISCOVERY_STATE_FILE


class DeviceRegistry:
    def __init__(self):
        self._devices = {}
        self._lock = threading.Lock()

    def _read_state(self):
        """Read the latest device state from the shared JSON file."""

        try:
            with open(
                DISCOVERY_STATE_FILE,
                "r",
                encoding="utf-8"
            ) as file:
                data = json.load(file)

            if isinstance(data, dict):
                return data

        except (FileNotFoundError, json.JSONDecodeError, OSError):
            pass

        return {}

    def _write_state(self):
        """Write device state atomically."""

        DISCOVERY_STATE_FILE.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        temp_file = DISCOVERY_STATE_FILE.with_suffix(".tmp")

        with open(
            temp_file,
            "w",
            encoding="utf-8"
        ) as file:
            json.dump(
                self._devices,
                file,
                indent=4
            )

            file.flush()
            os.fsync(file.fileno())

        os.replace(
            temp_file,
            DISCOVERY_STATE_FILE
        )

    def update_device(
        self,
        device_id,
        device_type,
        ip_address,
        network_mode,
        services=None,
        interface_name=None
    ):
        """Register or update a device and its network interface."""

        now = time.time()

        with self._lock:
            self._devices = self._read_state()

            previous = self._devices.get(device_id, {})

            interfaces = previous.get("interfaces", {})

            if not isinstance(interfaces, dict):
                interfaces = {}

            interface_key = (
                interface_name
                if interface_name
                else ip_address
            )

            interfaces[interface_key] = {
                "ip_address": ip_address,
                "network_mode": network_mode,
                "last_seen": now,
                "status": "ONLINE",
            }

            self._devices[device_id] = {
                "device_id": device_id,
                "device_type": device_type,
                "ip_address": ip_address,
                "network_mode": network_mode,
                "services": (
                    services
                    if services is not None
                    else previous.get("services", {})
                ),
                "interfaces": interfaces,
                "last_seen": now,
                "status": "ONLINE",
            }

            self._write_state()

            return self._devices[device_id].copy()

    def get_device(self, device_id):
        """Return one device from the latest shared state."""

        with self._lock:
            self._devices = self._read_state()

            device = self._devices.get(device_id)

            if device is None:
                return None

            return device.copy()

    def get_all_devices(self):
        """Return all devices from the latest shared state."""

        with self._lock:
            self._devices = self._read_state()

            return {
                device_id: device.copy()
                for device_id, device in self._devices.items()
            }

    def refresh_status(self, timeout):
        """Refresh device and interface status."""

        now = time.time()

        with self._lock:
            self._devices = self._read_state()

            changed = False

            for device in self._devices.values():
                elapsed = now - device["last_seen"]

                new_status = (
                    "ONLINE" if elapsed <= timeout else "OFFLINE"
                )

                if device["status"] != new_status:
                    device["status"] = new_status
                    changed = True

                interfaces = device.get("interfaces", {})

                if isinstance(interfaces, dict):
                    for interface in interfaces.values():
                        interface_elapsed = (
                            now - interface.get("last_seen", 0)
                        )

                        interface_status = (
                            "ONLINE"
                            if interface_elapsed <= timeout
                            else "OFFLINE"
                        )

                        if interface.get("status") != interface_status:
                            interface["status"] = interface_status
                            changed = True

            if changed:
                self._write_state()

    def remove_device(self, device_id):
        """Remove a device from the shared registry."""

        with self._lock:
            self._devices = self._read_state()

            removed = self._devices.pop(device_id, None)

            if removed is not None:
                self._write_state()
                return True

            return False


# Shared registry instance
device_registry = DeviceRegistry()
