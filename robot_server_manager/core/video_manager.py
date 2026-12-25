# -*- coding: utf-8 -*-
"""Kiểm tra luồng RTSP và gửi lệnh điều khiển camera đến Raspberry Pi."""

import socket
import re
import subprocess
from urllib.parse import urlparse


class VideoManager:
    def __init__(self, settings):
        self.settings = settings

    def is_receiving(self):
        """Gửi RTSP DESCRIBE để xác nhận MediaMTX đang có luồng camera."""
        url = self.settings.get("video_rtsp_url", "rtsp://127.0.0.1:8554/camera")
        parsed = urlparse(url)
        if parsed.scheme != "rtsp" or not parsed.hostname:
            return False
        port = parsed.port or 554
        request = (
            f"DESCRIBE {url} RTSP/1.0\r\n"
            "CSeq: 1\r\n"
            "Accept: application/sdp\r\n\r\n"
        ).encode("ascii")
        try:
            with socket.create_connection((parsed.hostname, port), timeout=2) as sock:
                sock.settimeout(2)
                sock.sendall(request)
                response = sock.recv(4096).decode("latin1", errors="replace")
            return "RTSP/1.0 200" in response
        except OSError:
            return False

    def send_camera_command(self, robot, action):
        """Gửi ON/RST/OFF bằng SSH đến dịch vụ camera trên Pi."""
        commands = {
            "ON": "sudo systemctl start robot-camera.service",
            "RST": "sudo systemctl restart robot-camera.service",
            "OFF": "sudo systemctl stop robot-camera.service",
        }
        if action not in commands:
            return False, "Lệnh không hợp lệ."
        return self._ssh(robot, commands[action])

    def _ssh(self, robot, command):
        """Thực thi một lệnh SSH, không mở cửa sổ CMD."""
        ip = (robot or {}).get("ip") or (robot or {}).get("name")
        user = (robot or {}).get("user") or self.settings.get("ssh_user", "robot")
        import os
        key = (robot or {}).get("ssh_key")
        if not key and (robot or {}).get("id") == "robot-01":
            key = self.settings.get("ssh_key", "~/.ssh/robot_backend_ed25519")
        if not key:
            safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", str((robot or {}).get("id", "robot")))
            key = f"~/.ssh/{safe_id}_ed25519"
        key = os.path.expanduser(key)
        if not ip:
            return False, "Robot chưa có địa chỉ IP."
        args = ["ssh", "-i", key, "-o", "BatchMode=yes",
                "-o", "ConnectTimeout=5", f"{user}@{ip}", command]
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            result = subprocess.run(args, capture_output=True, text=True, timeout=12, creationflags=creationflags)
            message = (result.stdout or result.stderr).strip()
            return result.returncode == 0, message or ("Đã gửi lệnh." if result.returncode == 0 else "SSH thất bại.")
        except Exception as exc:
            return False, str(exc)
