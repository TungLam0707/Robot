# -*- coding: utf-8 -*-
"""Liên kết giao diện PAGE với các chức năng Robot Server Manager."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext
from pathlib import Path

from core.process_manager import ProcessManager
from core.robot_manager import RobotManager
from core.video_manager import VideoManager

# PAGE import module hỗ trợ bằng tên top-level, dùng chung một module/root.
sys.modules.setdefault("robot_server_manager_support", sys.modules[__name__])

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_DIR = os.path.join(ROOT, "gui")
SETTINGS_PATH = os.path.join(ROOT, "config", "settings.json")
root = None


def _settings():
    with open(SETTINGS_PATH, encoding="utf-8") as stream:
        data = json.load(stream)
    data["robot_root"] = os.path.expandvars(data.get("robot_root", r"D:\robot"))
    data.setdefault("ssh_user", "robot")
    data.setdefault("ssh_key", "~/.ssh/robot_backend_ed25519")
    data.setdefault("refresh_interval_ms", 3000)
    data.setdefault("robots_file", "data/robots.json")
    return data


class ManagerApp:
    SERVICES = ("discovery", "backend", "frontend", "mediamtx", "video")

    def __init__(self, window):
        self.window = window
        self.settings = _settings()
        self.process_error = None
        try:
            self.process = ProcessManager(self.settings["robot_root"])
        except Exception as exc:
            self.process = None
            self.process_error = str(exc)
        self.robots = RobotManager(os.path.join(ROOT, self.settings["robots_file"]))
        self.video = VideoManager(self.settings)
        self.ui = None
        self.status_labels = {}
        self.current_robot_id = None
        self.quick_command = None
        self._refresh_in_progress = False
        self._refresh_lock = threading.Lock()
        self._closing = False
        self._action_running = False
        self._build()
        self._bind()
        self._refresh()
        self.window.after(self.settings["refresh_interval_ms"], self._poll)

    def _build(self):
        from robot_server_manager import MainUI
        self.ui = MainUI(self.window)
        self.window.title("Robot Server Manager")
        self.window.geometry("1120x760")
        self.window.minsize(980, 680)
        self.window.configure(bg="#eef2f7")
        try:
            self.window.iconname("Robot Server Manager")
        except tk.TclError:
            pass

        # Giữ nguyên widget PAGE để người dùng tiếp tục chỉnh sửa bằng file .tcl.
        for index, service in enumerate(self.SERVICES, 1):
            title = getattr(self.ui, f"Server{index}", None)
            if title:
                label = tk.Label(
                    title.master, text="Đang kiểm tra...", bg="#e8eef6",
                    fg="#475569", anchor="w", padx=7,
                    font=("Segoe UI", 9, "bold")
                )
                info = title.place_info()
                label.place(
                    relx=0.31, rely=float(info.get("rely", 0)),
                    relwidth=0.48, height=19
                )
                self.status_labels[service] = label

        self._apply_theme(self.window)
        self._robot_menu()
        self._quick_menu()

    def _apply_theme(self, widget):
        """Áp dụng giao diện sáng đồng bộ mà không thay đổi cấu trúc PAGE."""
        bg = "#eef2f7"
        for child in widget.winfo_children():
            try:
                kind = child.winfo_class()
                if kind in ("Frame", "Labelframe"):
                    child.configure(bg=bg)
                elif kind == "Label":
                    old = str(child.cget("background")).lower()
                    # Giữ các nhãn trạng thái xanh/đỏ, làm sạch nền mặc định.
                    if old in ("#d9d9d9", "systembuttonface", "white"):
                        child.configure(bg=bg)
                    child.configure(font=("Segoe UI", 9))
                elif kind == "Button":
                    child.configure(
                        bg="#ffffff", fg="#1e293b",
                        activebackground="#dbeafe", activeforeground="#1d4ed8",
                        relief="flat", bd=0, cursor="hand2",
                        font=("Segoe UI", 9, "bold"),
                        highlightthickness=1, highlightbackground="#d7e0eb"
                    )
                elif kind == "Menubutton":
                    child.configure(bg="#ffffff", fg="#1e293b", relief="flat")
            except tk.TclError:
                pass
            self._apply_theme(child)

    def _bind(self):
        u = self.ui
        u.StartALL.configure(command=lambda: self._run_action("start_all"))
        u.EndALL.configure(command=lambda: self._run_action("stop_all"))
        u.RestartALL.configure(command=lambda: self._run_action("restart_all"))
        u.CheckSystem.configure(command=self.check_requirements)
        u.FixRequirement.configure(command=self.fix_now)
        u.FixRequirementv2.configure(command=self.fix_manual)
        for i, key in enumerate(self.SERVICES, 1):
            getattr(u, f"OnService{i}").configure(
                command=lambda k=key: self._service_action(k, "ON"))
            getattr(u, f"RstService{i}").configure(
                command=lambda k=key: self._service_action(k, "RST"))
            getattr(u, f"OffService{i}").configure(
                command=lambda k=key: self._service_action(k, "OFF"))
            # CMD tạm để trống; Log mở nhật ký riêng của từng dịch vụ Windows.
            getattr(u, f"CMDService{i}").configure(command=lambda: None)
            getattr(u, f"LogService{i}").configure(
                command=(lambda k=key: self._open_service_log(k)) if key != "video"
                else (lambda: None)
            )
        u.SSHCommand.configure(command=self.open_ssh)
        u.SendCommand.configure(command=self.send_quick_command)
        self._update_server_info()

    def _safe_after(self, callback):
        if self._closing:
            return
        try:
            self.window.after(0, callback)
        except tk.TclError:
            self._closing = True

    def _run_action(self, method):
        if self._action_running:
            messagebox.showinfo("Đang xử lý", "Một thao tác hệ thống khác đang chạy. Vui lòng đợi hoàn tất.")
            return
        if not self.process:
            messagebox.showerror("Robot Server Manager", self.process_error or "Không khởi tạo được Process Manager.")
            return

        self._action_running = True
        self._set_action_controls(False)

        def work():
            try:
                result = getattr(self.process, method)()
                self._safe_after(lambda: self._show_result(result))
            except Exception as exc:
                error = str(exc)
                self._safe_after(lambda: messagebox.showerror("Lỗi thao tác", error))
            finally:
                self._safe_after(self._finish_action)
        threading.Thread(target=work, daemon=True, name=f"Action-{method}").start()

    def _set_action_controls(self, enabled):
        state = "normal" if enabled else "disabled"
        for name in ("StartALL", "EndALL", "RestartALL"):
            try:
                getattr(self.ui, name).configure(state=state)
            except tk.TclError:
                pass
        for i in range(1, 5):
            for prefix in ("OnService", "RstService", "OffService"):
                try:
                    getattr(self.ui, f"{prefix}{i}").configure(state=state)
                except tk.TclError:
                    pass

    def _finish_action(self):
        self._action_running = False
        self._set_action_controls(True)

    def _show_result(self, result):
        self._refresh()
        success = bool(result.get("success"))
        details = result.get("message")
        if not details:
            details = {
                "STARTED": "Đã khởi động và xác nhận các dịch vụ.",
                "STOPPED": "Đã dừng các dịch vụ.",
                "RESTARTED": "Đã khởi động lại các dịch vụ.",
                "START_TIMEOUT": "Một dịch vụ không phản hồi đúng thời hạn.",
                "START_FAILED": "Không thể khởi động đầy đủ các dịch vụ.",
                "STOP_INCOMPLETE": "Một số dịch vụ chưa xác nhận dừng.",
            }.get(result.get("status"), str(result))
        if result.get("failed_service"):
            details += f"\nDịch vụ gặp lỗi: {result['failed_service']}"
        if success:
            messagebox.showinfo("Robot Server Manager", details)
        else:
            messagebox.showwarning("Robot Server Manager", details)

    def _open_service_log(self, service_key):
        log_path = os.path.join(ROOT, "logs", f"{service_key}.log")
        if not os.path.isfile(log_path):
            messagebox.showinfo("Nhật ký dịch vụ", f"Chưa có nhật ký cho dịch vụ này.\\n\\n{log_path}")
            return
        try:
            with open(log_path, "r", encoding="utf-8", errors="replace") as stream:
                content = stream.read()[-180000:]
            self._show_text(f"Log · {service_key}", content or "Nhật ký đang trống.", height=25)
        except OSError as exc:
            messagebox.showerror("Không mở được nhật ký", str(exc))

    def _service_action(self, key, action):
        if self._action_running:
            messagebox.showinfo("Đang xử lý", "Vui lòng đợi thao tác hệ thống hoàn tất.")
            return
        if key == "video":
            robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
            if not robot:
                messagebox.showwarning("Stream Video", "Hãy chọn Robot trước.")
                return
            def work_video():
                ok, msg = self.video.send_camera_command(robot, action)
                self._safe_after(lambda: messagebox.showinfo(
                    "Stream Video" if ok else "Lỗi điều khiển camera", msg))
                self._safe_after(self._refresh)
            threading.Thread(target=work_video, daemon=True).start()
            return

        if not self.process:
            messagebox.showerror("Lỗi", self.process_error or "Process Manager chưa sẵn sàng.")
            return
        methods = {"ON": "start_service", "OFF": "stop_service", "RST": "restart_service"}

        def work():
            try:
                result = getattr(self.process, methods[action])(key)
                self._safe_after(self._refresh)
                if not result.get("success"):
                    msg = result.get("message", str(result))
                    self._safe_after(lambda: messagebox.showwarning("Lỗi dịch vụ", msg))
            except Exception as exc:
                msg = str(exc)
                self._safe_after(lambda: messagebox.showerror("Lỗi dịch vụ", msg))
        threading.Thread(target=work, daemon=True).start()

    def _refresh(self):
        if not self.process:
            for label in self.status_labels.values():
                label.configure(text="N/A", fg="#64748b")
            return
        with self._refresh_lock:
            if self._refresh_in_progress or self._closing:
                return
            self._refresh_in_progress = True

        def work():
            try:
                statuses = self.process.get_all_status()
                video_active = self.video.is_receiving()
                robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
                robot_online = self._probe_robot(robot)
                self._safe_after(lambda: self._apply_refresh(statuses, video_active, robot_online))
            except Exception:
                pass
            finally:
                with self._refresh_lock:
                    self._refresh_in_progress = False
        threading.Thread(target=work, daemon=True, name="RobotStatusRefresh").start()

    def _probe_robot(self, robot):
        if not robot:
            return None
        ip = robot.get("ip") or robot.get("name")
        if not ip:
            return False
        try:
            with socket.create_connection((ip, 22), timeout=1.2):
                return True
        except OSError:
            return False

    def _apply_refresh(self, statuses, video_active, robot_online=None):
        for key, data in statuses.items():
            label = self.status_labels.get(key)
            if not label:
                continue
            status = data.get("status")
            if status == "RUNNING":
                pids = data.get("pids") or []
                label.configure(text=f"Đang chạy  ·  PID {', '.join(map(str, pids)) or 'N/A'}",
                                 bg="#dcfce7", fg="#166534")
            elif status == "STOPPED":
                label.configure(text="Đang dừng", bg="#fee2e2", fg="#991b1b")
            else:
                label.configure(text="Không xác định", bg="#fef3c7", fg="#92400e")
        if "video" in self.status_labels:
            self.status_labels["video"].configure(
                text="Có video" if video_active else "Không có video",
                bg="#dcfce7" if video_active else "#fee2e2",
                fg="#166534" if video_active else "#991b1b")
        self._update_server_info()
        self._update_robot_status(robot_online)

    def _poll(self):
        if self._closing:
            return
        self._refresh()
        self.window.after(self.settings["refresh_interval_ms"], self._poll)

    def _update_server_info(self):
        host = None
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(("8.8.8.8", 80))
                host = sock.getsockname()[0]
        except OSError:
            try:
                host = socket.gethostbyname(socket.gethostname())
            except OSError:
                host = "127.0.0.1"
        self.ui.IPname.configure(text=f"IP: {host}")
        self.ui.URLServerName.configure(text=f"Đường dẫn: http://{host}:8090")

    def _robot_menu(self):
        menu = self.ui.tLa94_men95_m
        menu.delete(0, "end")
        records = self.robots.list_robots()
        for robot in records:
            rid = robot.get("id", "")
            menu.add_command(label=f"{rid}  ({robot.get('name') or robot.get('ip') or 'chưa có IP'})",
                             command=lambda x=rid: self.select_robot(x))
        if records:
            selected = self.current_robot_id if any(r.get("id") == self.current_robot_id for r in records) else records[0]["id"]
            self.select_robot(selected)
        else:
            self.current_robot_id = None
            self.ui.ListRobot.configure(text="Chưa có Robot")
        menu.add_separator()
        menu.add_command(label="＋  Thêm Robot", command=self._add_robot)
        menu.add_command(label="✎  Sửa Robot đang chọn", command=self._edit_robot)
        menu.add_command(label="✕  Xóa Robot đang chọn", command=self._delete_robot)

    def _next_robot_id(self):
        existing = {str(r.get("id", "")) for r in self.robots.list_robots()}
        number = 1
        while f"robot-{number:02d}" in existing:
            number += 1
        return f"robot-{number:02d}"

    def _add_robot(self):
        self._robot_form()

    def _edit_robot(self):
        if not self.current_robot_id:
            messagebox.showinfo("Quản lý Robot", "Chưa có Robot được chọn.")
            return
        robot = self.robots.get_robot(self.current_robot_id)
        if robot:
            self._robot_form(robot)

    def _delete_robot(self):
        if not self.current_robot_id:
            messagebox.showinfo("Quản lý Robot", "Chưa có Robot được chọn.")
            return
        rid = self.current_robot_id
        if not messagebox.askyesno("Xóa Robot", f"Bạn có chắc muốn xóa hồ sơ {rid}?"):
            return
        self.robots.delete(rid)
        self.current_robot_id = None
        self._robot_menu()
        self._update_robot_status()

    def _robot_form(self, robot=None):
        editing = robot is not None
        win = tk.Toplevel(self.window)
        win.title("Sửa hồ sơ Robot" if editing else "Thêm Robot")
        win.geometry("430x330")
        win.resizable(False, False)
        win.configure(bg="#eef2f7")
        win.transient(self.window)
        win.grab_set()

        fields = [
            ("ID quản lý", "id", robot.get("id", "") if editing else self._next_robot_id()),
            ("Tên / Hostname", "name", robot.get("name", "") if editing else ""),
            ("Địa chỉ IP / Host", "ip", robot.get("ip", "") if editing else ""),
            ("Kiểu mạng", "network", robot.get("network", "LAN") if editing else "LAN"),
        ]
        variables = {}
        for row, (caption, key, value) in enumerate(fields):
            tk.Label(win, text=caption, bg="#eef2f7", fg="#334155",
                     font=("Segoe UI", 9, "bold")).place(x=24, y=24 + row * 58)
            var = tk.StringVar(value=value)
            entry = tk.Entry(win, textvariable=var, font=("Segoe UI", 10),
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground="#cbd5e1", highlightcolor="#3b82f6")
            entry.place(x=24, y=47 + row * 58, width=380, height=30)
            if editing and key == "id":
                entry.configure(state="readonly")
            variables[key] = var

        def save():
            rid = variables["id"].get().strip()
            name = variables["name"].get().strip()
            ip = variables["ip"].get().strip()
            network = variables["network"].get().strip() or "LAN"
            if not rid or not (name or ip):
                messagebox.showwarning("Thiếu thông tin", "Cần có ID và ít nhất Tên hoặc địa chỉ IP.", parent=win)
                return
            record = {
                **(robot or {}),
                "id": rid, "name": name, "ip": ip, "network": network,
                "enabled": (robot or {}).get("enabled", True),
            }
            try:
                self.robots.upsert(record)
                self.current_robot_id = rid
                self._robot_menu()
                self.select_robot(rid)
                win.destroy()
            except Exception as exc:
                messagebox.showerror("Không lưu được Robot", str(exc), parent=win)

        tk.Button(win, text="Lưu hồ sơ", command=save, bg="#2563eb", fg="white",
                  activebackground="#1d4ed8", activeforeground="white",
                  relief="flat", font=("Segoe UI", 10, "bold"), cursor="hand2").place(
                      x=264, y=276, width=140, height=34)

    def select_robot(self, robot_id):
        self.current_robot_id = robot_id
        self.ui.ListRobot.configure(text=robot_id)
        self._update_robot_status()

    def _update_robot_status(self, online=None):
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            self.ui.RobotStatus.configure(text="Chưa chọn")
            self.ui.RobotNetwork.configure(text="N/A")
            self.ui.RobotID.configure(text="N/A")
            return
        self.ui.RobotID.configure(text=robot.get("id", "N/A"))
        self.ui.RobotNetwork.configure(text=robot.get("network", "LAN"))
        if online is True:
            self.ui.RobotStatus.configure(text="Online")
        elif online is False:
            self.ui.RobotStatus.configure(text="Offline")
        else:
            self.ui.RobotStatus.configure(text="Đang kiểm tra...")

    def _quick_menu(self):
        menu = self.ui.tLa94_men102_m
        menu.delete(0, "end")
        for label, command in [
            ("Khởi động lại Robot", "sudo reboot"),
            ("Tắt Robot", "sudo shutdown -h now"),
            ("Kiểm tra camera", "systemctl status robot-camera.service"),
            ("Kiểm tra Discovery", "systemctl status robot-discovery.service"),
        ]:
            menu.add_command(label=label, command=lambda l=label, c=command: self._set_quick(l, c))
        self.quick_command = None

    def _set_quick(self, label, command):
        self.quick_command = command
        self.ui.QuickCommand.configure(text=label)

    def send_quick_command(self):
        if not self.quick_command:
            messagebox.showwarning("Lệnh nhanh", "Hãy chọn lệnh trước.")
            return
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            messagebox.showwarning("Lệnh nhanh", "Hãy chọn Robot trước.")
            return
        def work():
            ok, msg = self.video._ssh(robot, self.quick_command)
            self._safe_after(lambda: messagebox.showinfo("Lệnh nhanh" if ok else "Lỗi", msg))
        threading.Thread(target=work, daemon=True).start()

    def open_ssh(self):
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            messagebox.showwarning("SSH", "Hãy chọn Robot trước.")
            return
        ip = robot.get("ip") or robot.get("name")
        if not ip:
            messagebox.showwarning("SSH", "Robot chưa có địa chỉ IP.")
            return
        user = self.settings.get("ssh_user", "robot")
        key = os.path.expanduser(self.settings.get("ssh_key", "~/.ssh/robot_backend_ed25519"))
        try:
            subprocess.Popen(
                ["powershell.exe", "-NoExit", "-Command",
                 f'& ssh -i "{key}" "{user}@{ip}"'],
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            )
        except Exception as exc:
            messagebox.showerror("SSH", str(exc))

    def _python312(self):
        launcher = shutil.which("py")
        candidates = []
        if launcher:
            candidates.append([launcher, "-3.12", "-c", "import sys;print(sys.executable)"])
        if sys.version_info[:2] == (3, 12):
            candidates.append([sys.executable, "-c", "import sys;print(sys.executable)"])
        for command in candidates:
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=8,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                candidate = result.stdout.strip()
                if result.returncode == 0 and candidate:
                    version = subprocess.run([candidate, "--version"], capture_output=True, text=True,
                                             timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if "Python 3.12." in (version.stdout + version.stderr):
                        return candidate
            except Exception:
                continue
        return None

    def _backend_python(self):
        return os.path.join(self.settings["robot_root"], "robot_web_dashboard_backend",
                            ".venv", "Scripts", "python.exe")

    def _requirements_file(self):
        return os.path.join(self.settings["robot_root"], "robot_web_dashboard_backend",
                            "requirements.txt")

    def _get_missing_backend_packages(self):
        """Kiểm tra phiên bản đã cài theo requirements, không cần mạng."""
        python = self._backend_python()
        req = self._requirements_file()
        if not os.path.isfile(python):
            return None, f"Không tìm thấy Python Backend .venv:\n{python}"
        if not os.path.isfile(req):
            return None, f"Không tìm thấy requirements.txt:\n{req}"

        checker = r"""
import json, sys
from importlib import metadata
try:
    from pip._vendor.packaging.requirements import Requirement
except Exception:
    from packaging.requirements import Requirement

requirements_file = sys.argv[1]
missing = []
with open(requirements_file, encoding="utf-8") as stream:
    for raw in stream:
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        try:
            requirement = Requirement(line)
            if requirement.marker and not requirement.marker.evaluate():
                continue
            if requirement.url:
                continue
            try:
                installed = metadata.version(requirement.name)
            except metadata.PackageNotFoundError:
                missing.append(line)
                continue
            if requirement.specifier and not requirement.specifier.contains(installed, prereleases=True):
                missing.append(f"{line} (đã cài: {installed})")
        except Exception:
            missing.append(f"{line} (không đọc được yêu cầu)")
print(json.dumps(missing, ensure_ascii=False))
"""
        try:
            result = subprocess.run(
                [python, "-c", checker, req], capture_output=True, text=True,
                timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            if result.returncode:
                return None, (result.stderr or result.stdout or "Không thể đọc package metadata.")[-3000:]
            return json.loads(result.stdout.strip() or "[]"), None
        except subprocess.TimeoutExpired:
            return None, "Kiểm tra package quá thời gian 45 giây."
        except Exception as exc:
            return None, str(exc)

    def check_requirements(self):
        def work():
            lines = ["KIỂM TRA MÔI TRƯỜNG ROBOT SERVER MANAGER", "=" * 54]
            python312 = self._python312()
            if python312:
                lines += [f"Python 3.12: ĐẠT", python312]
                try:
                    tkcheck = subprocess.run(
                        [python312, "-c", "import tkinter; print(tkinter.TkVersion)"],
                        capture_output=True, text=True, timeout=10,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                    lines.append("Tkinter: ĐẠT" + (f" (v{tkcheck.stdout.strip()})" if tkcheck.returncode == 0 else ""))
                    if tkcheck.returncode:
                        lines.append(tkcheck.stderr[-1000:])
                except Exception as exc:
                    lines.append(f"Tkinter: LỖI ({exc})")
            else:
                lines += ["Python 3.12: THIẾU", "Tkinter: CHƯA THỂ KIỂM TRA"]

            missing, error = self._get_missing_backend_packages()
            lines.append("")
            if error:
                lines += ["Backend .venv: LỖI KIỂM TRA", error]
            elif missing:
                lines += ["Backend packages: CHƯA ĐẠT", *[f"  • {item}" for item in missing]]
            else:
                lines += ["Backend packages: ĐẠT", "Tất cả ràng buộc trong requirements.txt đã được đáp ứng."]
            content = "\n".join(lines)
            self._safe_after(lambda: self._show_text("Kết quả kiểm tra Requirements", content, height=23))
        threading.Thread(target=work, daemon=True, name="RequirementsCheck").start()

    def fix_now(self):
        python = self._backend_python()
        req = self._requirements_file()
        if not os.path.isfile(req):
            messagebox.showerror("Fix Now", f"Không tìm thấy requirements.txt:\n{req}")
            return
        python312 = self._python312()
        if not python312:
            messagebox.showerror("Fix Now", "Chưa tìm thấy Python 3.12 64-bit. Hãy cài Python 3.12 trước.")
            return

        def work():
            try:
                if not os.path.isfile(python):
                    venv_dir = os.path.dirname(os.path.dirname(python))
                    os.makedirs(os.path.dirname(venv_dir), exist_ok=True)
                    create = subprocess.run(
                        [python312, "-m", "venv", venv_dir],
                        capture_output=True, text=True, timeout=180,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                    if create.returncode:
                        raise RuntimeError((create.stderr or create.stdout)[-3000:])
                subprocess.run(
                    [python, "-m", "ensurepip", "--upgrade"],
                    capture_output=True, text=True, timeout=180,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                upgrade = subprocess.run(
                    [python, "-m", "pip", "install", "--upgrade", "pip"],
                    capture_output=True, text=True, timeout=300,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                if upgrade.returncode:
                    raise RuntimeError("Không cập nhật được pip:\n" + (upgrade.stderr or upgrade.stdout)[-2500:])
                result = subprocess.run(
                    [python, "-m", "pip", "install", "--upgrade", "-r", req],
                    capture_output=True, text=True, timeout=1200,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
                if result.returncode == 0:
                    msg = "Đã cài đặt/đồng bộ requirements vào đúng Backend .venv.\n\n" + (result.stdout[-2500:] or "Hoàn tất.")
                else:
                    msg = "Cài đặt thất bại:\n" + (result.stderr or result.stdout)[-3500:]
            except subprocess.TimeoutExpired:
                msg = "Quá thời gian thao tác. Kiểm tra mạng và thử lại."
            except Exception as exc:
                msg = str(exc)
            self._safe_after(lambda: messagebox.showinfo("Fix Now", msg))
        threading.Thread(target=work, daemon=True, name="RequirementsInstall").start()

    def fix_manual(self):
        python = self._backend_python()
        req = self._requirements_file()
        py312 = self._python312()
        venv_dir = os.path.dirname(os.path.dirname(python))
        lines = [
            "FIX MANUAL · LỆNH POWERSHELL",
            "=" * 58,
            "",
            "# A. Xác nhận Python 3.12 và Tkinter của ứng dụng",
            "py -3.12 --version",
            'py -3.12 -c "import tkinter; print(tkinter.TkVersion)"',
            "",
            "# B. Tạo Backend .venv nếu chưa tồn tại",
            f'if (-not (Test-Path "{python}")) {{ py -3.12 -m venv "{venv_dir}" }}',
            "",
            "# C. Cập nhật pip và đồng bộ tất cả package vào đúng Backend .venv",
            f'& "{python}" -m ensurepip --upgrade',
            f'& "{python}" -m pip install --upgrade pip',
            f'& "{python}" -m pip install --upgrade -r "{req}"',
            "",
            "# D. Kiểm tra xung đột và package đã cài",
            f'& "{python}" -m pip check',
            f'& "{python}" -m pip list',
            "",
            "# MediaMTX cần có mediamtx.exe và mediamtx.yml tại:",
            os.path.join(self.settings["robot_root"], "mediamtx"),
            "",
            "# Frontend là web tĩnh, không có requirements pip riêng.",
        ]
        if py312:
            lines.insert(4, f"# Python 3.12 đang được tìm thấy tại: {py312}")
        self._show_text("Fix Manual - Lệnh PowerShell", "\n".join(lines), height=27)

    def _show_text(self, title, content, height=16):
        win = tk.Toplevel(self.window)
        win.title(title)
        win.geometry(f"760x{min(max(height * 22, 360), 720)}")
        win.minsize(620, 320)
        win.configure(bg="#eef2f7")
        box = scrolledtext.ScrolledText(
            win, wrap="word", font=("Cascadia Code", 10),
            bg="#111827", fg="#e5e7eb", insertbackground="white",
            relief="flat", padx=12, pady=12
        )
        box.pack(fill="both", expand=True, padx=12, pady=12)
        box.insert("1.0", content)
        box.configure(state="disabled")
        win.transient(self.window)

    def on_close(self):
        self._closing = True
        self.window.destroy()


def main():
    global root
    root = tk.Tk()
    if PAGE_DIR not in sys.path:
        sys.path.insert(0, PAGE_DIR)
    app = ManagerApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
