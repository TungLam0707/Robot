# -*- coding: utf-8 -*-
"""Cầu nối snapshot Discovery sang danh sách thiết bị khả dụng.

Discovery Windows sẽ ghi snapshot theo cấu trúc:
{"devices": [{"device_id": "...", "hostname": "...", "user": "robot",
"ip": "192.168.x.x", "connection": "LAN", "last_seen": 1790000000,
"online": true}]}
Đây là giao kèo trung gian; cần nối module Discovery thật vào snapshot này.
"""

import json
import time
from pathlib import Path


class DiscoveryBridge:
    def __init__(self, snapshot_path, stale_after=20):
        self.snapshot_path = Path(snapshot_path)
        self.stale_after = int(stale_after)

    def list_devices(self):
        try:
            data = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        raw = data.get("devices", []) if isinstance(data, dict) else []
        if isinstance(raw, dict):
            raw = list(raw.values())
        if not isinstance(raw, list):
            return []
        result = []
        now = time.time()
        for item in raw:
            if not isinstance(item, dict):
                continue
            device = dict(item)
            device["id"] = str(device.get("device_id") or device.get("robot_id") or device.get("id") or "").strip()
            device["hostname"] = str(device.get("hostname") or device.get("name") or "").strip()
            device["user"] = str(device.get("user") or "robot").strip()
            device["ip"] = str(device.get("ip") or device.get("address") or "").strip()
            device["connection"] = str(device.get("connection") or device.get("network") or "LAN").upper()
            if not device["ip"]:
                continue
            online = device.get("online", device.get("status") in ("ONLINE", "online", True))
            seen = device.get("last_seen") or device.get("last_seen_at")
            if seen is not None:
                try:
                    seen = float(seen)
                    if seen > 10**12:
                        seen /= 1000.0
                    online = bool(online) and (now - seen <= self.stale_after)
                except (TypeError, ValueError):
                    pass
            device["online"] = bool(online)
            if device["online"]:
                result.append(device)
        return result

    def is_available(self, robot):
        key = (str(robot.get("ip", "")), str(robot.get("connection", "")).upper())
        return any((d.get("ip"), d.get("connection")) == key for d in self.list_devices())
