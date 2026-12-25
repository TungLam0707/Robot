# -*- coding: utf-8 -*-
"""Quản lý hồ sơ kết nối Robot theo ID cố định."""

import json
import ipaddress
from pathlib import Path


class RobotManager:
    REQUIRED_FIELDS = ("id", "hostname", "user", "ip", "connection")

    def __init__(self, file_path):
        self.file_path = Path(file_path)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.file_path.exists():
            self._save({"robots": []})
        self._migrate_legacy_records()

    def _load(self):
        try:
            data = json.loads(self.file_path.read_text(encoding="utf-8"))
            return data if isinstance(data.get("robots"), list) else {"robots": []}
        except (OSError, ValueError, AttributeError):
            return {"robots": []}

    def _save(self, data):
        self.file_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=4), encoding="utf-8"
        )

    def _migrate_legacy_records(self):
        """Chuyển name/network cũ sang hostname/connection, giữ nguyên ID và IP."""
        data = self._load()
        changed = False
        for robot in data["robots"]:
            if "hostname" not in robot and robot.get("name"):
                robot["hostname"] = robot["name"]
                changed = True
            if "connection" not in robot and robot.get("network"):
                robot["connection"] = robot["network"]
                changed = True
            if "user" not in robot:
                robot["user"] = "robot"
                changed = True
            if "connection" not in robot:
                robot["connection"] = "LAN"
                changed = True
            # Bỏ các trường cũ sau khi đã chuyển đổi.
            for old_key in ("name", "network", "phone"):
                if old_key in robot:
                    robot.pop(old_key, None)
                    changed = True
        if changed:
            self._save(data)

    def list_robots(self):
        """Trả về các hồ sơ đã lưu, kể cả Robot đang offline."""
        return self._load()["robots"]

    def get_robot(self, robot_id):
        return next((r for r in self.list_robots() if r.get("id") == robot_id), None)

    @staticmethod
    def _validate(robot, records, replacing_id=None):
        clean = dict(robot)
        for field in RobotManager.REQUIRED_FIELDS:
            if not str(clean.get(field, "")).strip():
                raise ValueError(f"Thiếu thông tin bắt buộc: {field}.")
            clean[field] = str(clean[field]).strip()
        clean["connection"] = clean["connection"].upper()
        if clean["connection"] not in ("LAN", "WIFI", "4G", "VPN", "INTERNET"):
            raise ValueError("Connection phải là LAN, WIFI, 4G, VPN hoặc INTERNET.")
        try:
            clean["ip"] = str(ipaddress.ip_address(clean["ip"]))
        except ValueError:
            raise ValueError("IP không hợp lệ. Hãy nhập địa chỉ IPv4 hoặc IPv6.")
        for old in records:
            if old.get("id") != replacing_id:
                if old.get("id") == clean["id"]:
                    raise ValueError(f"ID {clean['id']} đã tồn tại.")
                old_connection = str(old.get("connection", old.get("network", ""))).upper()
                if old.get("ip") == clean["ip"] and old_connection == clean["connection"]:
                    raise ValueError(
                        f"IP {clean['ip']} đã được gán cho {old.get('id')} "
                        f"trên kết nối {clean['connection']}."
                    )
        return clean

    def upsert(self, robot):
        """Thêm/cập nhật theo ID. Một ID chỉ có một IP và một connection."""
        if not isinstance(robot, dict):
            raise ValueError("Hồ sơ Robot phải là đối tượng dữ liệu.")
        data = self._load()
        robot_id = str(robot.get("id", "")).strip()
        old = next((r for r in data["robots"] if r.get("id") == robot_id), None)
        merged = {**(old or {}), **robot}
        clean = self._validate(merged, data["robots"], replacing_id=robot_id if old else None)
        if old:
            index = data["robots"].index(old)
            data["robots"][index] = clean
        else:
            data["robots"].append(clean)
        self._save(data)
        return clean

    def delete(self, robot_id):
        """Xóa hồ sơ theo ID cố định."""
        data = self._load()
        before = len(data["robots"])
        data["robots"] = [r for r in data["robots"] if r.get("id") != robot_id]
        if len(data["robots"]) == before:
            return False
        self._save(data)
        return True
