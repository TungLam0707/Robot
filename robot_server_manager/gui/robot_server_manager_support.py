# -*- coding: utf-8 -*-
"""Liên kết giao diện PAGE với các chức năng của Robot Server Manager."""

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
import tempfile
import shutil
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk, ttk

from core.process_manager import ProcessManager
from core.robot_manager import RobotManager
from core.video_manager import VideoManager
from core.discovery_bridge import DiscoveryBridge
from core.robot_control_manager import RobotControlManager

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE_DIR = os.path.join(ROOT, "gui")
SETTINGS_PATH = os.path.join(ROOT, "config", "settings.json")
root = None

COLOR_RUNNING = "#008000"
COLOR_STOPPED = "#cc0000"
COLOR_NA = "#000000"


def _settings():
    with open(SETTINGS_PATH, encoding="utf-8") as stream:
        data = json.load(stream)
    data["robot_root"] = os.path.expandvars(data.get("robot_root", r"D:\robot"))
    return data


class ManagerApp:
    def __init__(self, window):
        self.window = window
        self.settings = _settings()
        self.process = ProcessManager()
        self.robots = RobotManager(os.path.join(ROOT, self.settings["robots_file"]))
        self.video = VideoManager(self.settings)
        self.discovery = DiscoveryBridge(os.path.join(ROOT, "config", "discovered_devices.json"))
        self.robot_control = RobotControlManager(max_workers=8)
        self.ui = None
        self.status_labels = {}
        self.current_robot_id = None
        # Ngăn các lượt kiểm tra nền chạy chồng lên nhau.
        self._refresh_in_progress = False
        self._refresh_lock = threading.Lock()
        self._build()
        self._bind()
        self._refresh()
        self.window.after(self.settings.get("refresh_interval_ms", 3000), self._poll)

    def _build(self):
        from robot_server_manager import MainUI

        self.ui = MainUI(self.window)
        self.window.title("Robot Server Manager")

        service_widgets = (
            ("discovery", "ServiceStatus1"),
            ("backend", "ServiceStatus2"),
            ("frontend", "ServiceStatus3"),
            ("mediamtx", "ServiceStatus4"),
            ("video", "ServiceStatus5"),
        )
        for service, widget_name in service_widgets:
            placeholder = getattr(self.ui, widget_name, None)
            if placeholder:
                info = placeholder.place_info()
                placeholder.place_forget()
                label = tk.Label(
                    placeholder.master,
                    text="N/A",
                    fg="black",
                    bg="#d9d9d9",
                    anchor="w",
                    relief="groove",
                    font=("Segoe UI", 9),
                )
                label.place(
                    relx=float(info.get("relx", 0)),
                    rely=float(info.get("rely", 0)),
                    width=int(float(info.get("width", 150))),
                    height=max(18, int(float(info.get("height", 15)))),
                    bordermode=info.get("bordermode", "ignore"),
                )
                self.status_labels[service] = label

        self._robot_menu()
        self._quick_menu()
        # Hiển thị đủ hostname, user và IP ngay trên thẻ Robot.
        self.robot_detail_label = tk.Label(
            self.ui.ROBOT, text="Hostname: N/A   |   User: N/A   |   IP: N/A",
            anchor="w", bg="#d9d9d9", fg="#202020", font=("Segoe UI", 9)
        )
        self.robot_detail_label.place(relx=0.02, rely=0.86, relwidth=0.96, height=22)
        self._build_setup_button()

    def _bind(self):
        u = self.ui
        u.StartALL.configure(command=lambda: self._run_action("start_all", "Đã gửi yêu cầu bật dịch vụ."))
        u.EndALL.configure(command=lambda: self._run_action("stop_all", "Đã gửi yêu cầu tắt dịch vụ."))
        u.RestartALL.configure(command=lambda: self._run_action("restart_all", "Đã gửi yêu cầu khởi động lại."))
        u.CheckSystem.configure(command=self.check_requirements)
        u.FixRequirement.configure(command=self.fix_now)
        u.FixRequirementv2.configure(command=self.fix_manual)
        for i, key in enumerate(("discovery", "backend", "frontend", "mediamtx", "video"), 1):
            getattr(u, f"OnService{i}").configure(command=lambda k=key: self._service_action(k, "ON"))
            getattr(u, f"RstService{i}").configure(command=lambda k=key: self._service_action(k, "RST"))
            getattr(u, f"OffService{i}").configure(command=lambda k=key: self._service_action(k, "OFF"))
            getattr(u, f"CMDService{i}").configure(command=lambda: None)
            getattr(u, f"LogService{i}").configure(command=lambda: None)
        u.SSHCommand.configure(command=self.open_ssh)
        u.SendCommand.configure(command=self.send_quick_command)
        self._update_server_info()

    def _run_action(self, method, message):
        def work():
            try:
                result = getattr(self.process, method)()
                self.window.after(0, lambda: self._show_result(result))
            except Exception as exc:
                self.window.after(0, lambda error=str(exc): messagebox.showerror("Lỗi", error))
        threading.Thread(target=work, daemon=True).start()

    def _show_result(self, result):
        self._refresh()
        if not result.get("success", False):
            messagebox.showwarning("Robot Server Manager", result.get("message", str(result)))
        else:
            messagebox.showinfo("Robot Server Manager", result.get("message", "Thao tác đã hoàn tất."))

    def _service_action(self, key, action):
        if key == "video":
            robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
            if not robot:
                messagebox.showwarning("Stream Video", "Hãy chọn Robot trước.")
                return
            def completed(future):
                try:
                    ok, msg = future.result()
                except Exception as exc:
                    ok, msg = False, str(exc)
                self.window.after(0, lambda: messagebox.showinfo("Stream Video" if ok else "Lỗi", msg))
            future = self.robot_control.submit(robot.get("id", "unknown"), self.video.send_camera_command, robot, action)
            future.add_done_callback(completed)
            return
        methods = {"ON": "start_service", "OFF": "stop_service", "RST": "restart_service"}
        def work():
            result = getattr(self.process, methods[action])(key)
            self.window.after(0, self._refresh)
            if not result.get("success", False):
                self.window.after(0, lambda: messagebox.showwarning("Lỗi", result.get("message", str(result))))
        threading.Thread(target=work, daemon=True).start()

    def _refresh(self):
        """Lên lịch kiểm tra nền, không chạy lệnh hệ thống trên luồng giao diện."""
        with self._refresh_lock:
            if self._refresh_in_progress:
                return
            self._refresh_in_progress = True

        def work():
            try:
                statuses = self.process.get_all_status()
                video_active = self.video.is_receiving()
                self.window.after(0, lambda: self._apply_refresh(statuses, video_active))
            except Exception:
                pass
            finally:
                with self._refresh_lock:
                    self._refresh_in_progress = False

        threading.Thread(target=work, daemon=True, name="RobotStatusRefresh").start()

    def _apply_refresh(self, statuses, video_active):
            for key, label in self.status_labels.items():
                if key == "video":
                    if video_active is True:
                        label.configure(text="Có video", fg="#008000")
                    elif video_active is False:
                        label.configure(text="Không có video", fg="#cc0000")
                    else:
                        label.configure(text="N/A", fg="black")
                    continue

                data = (statuses or {}).get(key) or {}
                state = data.get("status")
                if state == "RUNNING":
                    pids = data.get("pids") or []
                    suffix = f" (PID: {', '.join(map(str, pids))})" if pids else ""
                    label.configure(text=f"Đang chạy{suffix}", fg="#008000")
                elif state == "STOPPED":
                    label.configure(text="Đang dừng", fg="#cc0000")
                else:
                    label.configure(text="N/A", fg="black")

            self._update_server_info()
            self._robot_menu()
            self._update_robot_status()

    def _poll(self):
        self._refresh()
        self.window.after(self.settings.get("refresh_interval_ms", 3000), self._poll)

    def _update_server_info(self):
        try:
            host = socket.gethostbyname(socket.gethostname())
        except OSError:
            host = "N/A"
        self.ui.IPname.configure(text=f"IP: {host}")
        self.ui.URLServerName.configure(text="Đường dẫn: http://{}:8090".format(host))

    def _robot_menu(self):
        """Danh sách chia rõ thiết bị đã lưu và thiết bị Discovery chưa lưu."""
        menu = self.ui.tLa94_men95_m
        menu.delete(0, "end")
        saved = self.robots.list_robots()
        discovered = self.discovery.list_devices()
        saved_keys = {
            (str(r.get("ip", "")), str(r.get("connection", r.get("network", "LAN"))).upper())
            for r in saved
        }

        menu.add_command(label="HỒ SƠ ĐÃ LƯU", state="disabled")
        if saved:
            for robot in saved:
                rid = robot.get("id", "")
                conn = robot.get("connection", robot.get("network", "N/A"))
                available = self.discovery.is_available(robot)
                state = "Khả dụng" if available else "Không khả dụng"
                label = f"{state} | Đã lưu | {rid} | {conn} | {robot.get('ip', 'N/A')}"
                menu.add_command(label=label, command=lambda x=rid: self.select_robot(x))
        else:
            menu.add_command(label="Chưa có hồ sơ Robot", state="disabled")

        menu.add_separator()
        menu.add_command(label="THIẾT BỊ KHẢ DỤNG / CHƯA KẾT NỐI", state="disabled")
        available = [d for d in discovered if (d.get("ip"), d.get("connection")) not in saved_keys]
        if available:
            for device in available:
                label = "Khả dụng | Chưa kết nối | {} | {} | {}".format(
                    device.get("hostname") or device.get("id") or "Thiết bị mới",
                    device.get("connection", "LAN"), device.get("ip", "N/A")
                )
                menu.add_command(label=label, command=lambda d=dict(device): self._add_discovered_device(d))
        else:
            menu.add_command(label="Chưa phát hiện thiết bị mới (đang chờ Discovery)", state="disabled")

        if saved:
            selected = self.current_robot_id if any(r.get("id") == self.current_robot_id for r in saved) else saved[0]["id"]
            self.select_robot(selected)
        else:
            self.current_robot_id = None
            self.ui.ListRobot.configure(text="Chọn Robot")
            self._update_robot_status()

    def _add_discovered_device(self, device):
        """Mở bộ chọn Discovery và chọn sẵn thiết bị người dùng vừa nhấn."""
        self._open_discovery_device_picker(preselected=device)

    def select_robot(self, robot_id):
        self.current_robot_id = robot_id
        self.ui.ListRobot.configure(text=robot_id)
        self._update_robot_status()

    def _update_robot_status(self):
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            self.ui.StatusRobot.configure(text="Chưa chọn")
            self.ui.NetworkRobot.configure(text="N/A")
            self.ui.IDRobot.configure(text="N/A")
            if hasattr(self, "robot_detail_label"):
                self.robot_detail_label.configure(text="Hostname: N/A   |   User: N/A   |   IP: N/A")
            return
        self.ui.IDRobot.configure(text=robot.get("id", "N/A"))
        self.ui.NetworkRobot.configure(text=robot.get("connection", robot.get("network", "N/A")))
        available = self.discovery.is_available(robot)
        self.ui.StatusRobot.configure(text="Khả dụng | Đã lưu" if available else "Không khả dụng | Đã lưu")
        if hasattr(self, "robot_detail_label"):
            self.robot_detail_label.configure(
                text="Hostname: {}   |   User: {}   |   IP: {}".format(
                    robot.get("hostname") or robot.get("name") or "N/A",
                    robot.get("user") or "N/A",
                    robot.get("ip") or "N/A",
                )
            )
        if hasattr(self, "setup_robot_combo"):
            self._refresh_setup_robot_choices()

    def _quick_menu(self):
        menu = self.ui.tLa94_men102_m
        menu.delete(0, "end")
        for label, command in [
            ("Reboot", "sudo reboot"), ("Shutdown", "sudo shutdown -h now"),
            ("Kiểm tra camera", "systemctl status robot-camera.service"),
            ("Kiểm tra Discovery", "systemctl status robot-discovery.service"),
        ]:
            menu.add_command(label=label, command=lambda l=label, c=command: self._set_quick(l, c))
        self.quick_command = None

    def _set_quick(self, label, command):
        self.quick_command = command
        self.ui.QuickCommand.configure(text=label)

    def send_quick_command(self):
        if not getattr(self, "quick_command", None):
            messagebox.showwarning("Lệnh nhanh", "Hãy chọn lệnh trước.")
            return
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            messagebox.showwarning("Lệnh nhanh", "Hãy chọn Robot trước.")
            return
        ok, msg = self.video._ssh(robot, self.quick_command)
        messagebox.showinfo("Lệnh nhanh" if ok else "Lỗi", msg)












    def _show_text(self, title, content, height=16):
        win = tk.Toplevel(self.window)
        win.title(title)
        win.geometry(f"650x{height*22}")
        box = scrolledtext.ScrolledText(win, wrap="word", font=("Consolas", 10))
        box.pack(fill="both", expand=True, padx=8, pady=8)
        box.insert("1.0", content)
        box.configure(state="disabled")







    # ============================================================
    # CÁC CÔNG CỤ THIẾT LẬP MÁY WINDOWS MỚI
    # ============================================================

    def _build_setup_button(self):
        """Liên kết nút thiết lập bổ sung do PAGE tạo."""
        button = getattr(self.ui, "SetupTools", None)
        if button:
            button.configure(command=self.open_setup_panel)

    def open_setup_panel(self):
        """Mở bảng cấu hình Python, Firewall và SSH cho máy mới."""
        if getattr(self, "_setup_window", None) is not None:
            try:
                if self._setup_window.winfo_exists():
                    self._setup_window.lift()
                    return
            except tk.TclError:
                pass

        win = tk.Toplevel(self.window)
        self._setup_window = win
        win.title("Thiết lập máy mới | Robot Server Manager")
        win.geometry("710x650")
        win.minsize(680, 620)
        win.transient(self.window)

        outer = ttk.Frame(win, padding=14)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="THIẾT LẬP MÁY CHỦ", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Chuẩn bị Python, Firewall và kết nối SSH tới Robot.", foreground="#666666").pack(anchor="w", pady=(0, 10))

        py_box = ttk.LabelFrame(outer, text="1. Python 3.12 + Python Launcher", padding=10)
        py_box.pack(fill="x", pady=5)
        self.setup_python_status = tk.StringVar(value="Đang kiểm tra...")
        ttk.Label(py_box, textvariable=self.setup_python_status).pack(side="left", fill="x", expand=True)
        ttk.Button(py_box, text="Kiểm tra / Cài đặt", command=self.fix_now).pack(side="right")

        fw_box = ttk.LabelFrame(outer, text="2. Windows Firewall (Private Profile)", padding=10)
        fw_box.pack(fill="x", pady=5)
        self.setup_firewall_status = tk.StringVar(value="Chưa kiểm tra Firewall.")
        ttk.Label(fw_box, textvariable=self.setup_firewall_status, wraplength=430).pack(side="left", fill="x", expand=True)
        fw_buttons = ttk.Frame(fw_box)
        fw_buttons.pack(side="right")
        ttk.Button(fw_buttons, text="Check", command=self.check_firewall).pack(fill="x", pady=2)
        ttk.Button(fw_buttons, text="Fix tự động", command=self.fix_firewall).pack(fill="x", pady=2)

        ssh_box = ttk.LabelFrame(outer, text="3. Thiết lập SSH cho hồ sơ Robot", padding=10)
        ssh_box.pack(fill="x", pady=5)

        ttk.Label(ssh_box, text="Chọn hồ sơ ID").grid(row=0, column=0, sticky="w", padx=(0, 8), pady=3)
        self.setup_robot_var = tk.StringVar()
        self.setup_robot_combo = ttk.Combobox(ssh_box, textvariable=self.setup_robot_var,
                                               state="readonly", width=48)
        self.setup_robot_combo.grid(row=0, column=1, sticky="ew", pady=3)
        self.setup_robot_combo.bind("<<ComboboxSelected>>", self._on_setup_robot_selected)
        self.setup_robot_details = tk.StringVar(value="Chưa có hồ sơ Robot.")
        ttk.Label(ssh_box, textvariable=self.setup_robot_details, wraplength=610).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(2, 8)
        )

        ttk.Label(ssh_box, text="SSH user", width=12).grid(row=2, column=0, sticky="w", pady=3)
        self.setup_ssh_user = ttk.Entry(ssh_box, width=28)
        self.setup_ssh_user.grid(row=2, column=1, sticky="ew", pady=3)
        ttk.Label(ssh_box, text="Mật khẩu Pi", width=12).grid(row=3, column=0, sticky="w", pady=3)
        self.setup_ssh_password = ttk.Entry(ssh_box, show="*", width=28)
        self.setup_ssh_password.grid(row=3, column=1, sticky="ew", pady=3)
        profile_buttons = ttk.Frame(ssh_box)
        profile_buttons.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        ttk.Button(profile_buttons, text="Thêm hồ sơ", command=self.add_robot_profile).pack(side="left")
        ttk.Button(profile_buttons, text="Sửa hồ sơ đang chọn", command=self.edit_robot_profile).pack(side="left", padx=6)
        ttk.Button(profile_buttons, text="Tạo khóa và thiết lập SSH",
                   command=self.setup_ssh_key).pack(side="right")
        self.setup_ssh_status = tk.StringVar(value="Mật khẩu chỉ dùng trong lần thiết lập này, không được lưu.")
        ttk.Label(ssh_box, textvariable=self.setup_ssh_status, wraplength=610,
                  foreground="#555555").grid(row=5, column=0, columnspan=2, sticky="w", pady=(5, 0))
        ssh_box.columnconfigure(1, weight=1)
        self._refresh_setup_robot_choices()

        footer = ttk.Frame(outer)
        footer.pack(fill="x", pady=(10, 0))
        ttk.Button(footer, text="Đóng", command=win.destroy).pack(side="right")
        self._refresh_setup_python_status()
        self.check_firewall(silent=True)

    def add_robot_profile(self):
        """Chọn thiết bị đang được Discovery nhận diện rồi chỉ nhập hậu tố ID."""
        self._open_discovery_device_picker()

    def _open_discovery_device_picker(self, preselected=None):
        """Không cho nhập tay IP/hostname/user; chỉ chọn từ kết quả Discovery."""
        win = tk.Toplevel(self._setup_window)
        win.title("Chọn thiết bị khả dụng từ Discovery")
        win.geometry("650x430")
        win.minsize(600, 390)
        win.transient(self._setup_window)
        win.grab_set()

        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="THIẾT BỊ ĐƯỢC DISCOVERY NHẬN DIỆN",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(body, text="Discovery phải được khởi động trước. Chọn thiết bị trong danh sách, sau đó chỉ nhập phần ID phía sau robot-.",
                  wraplength=600).pack(anchor="w", pady=(4, 10))

        list_frame = ttk.Frame(body)
        list_frame.pack(fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical")
        device_list = tk.Listbox(list_frame, height=10, exportselection=False,
                                 yscrollcommand=scrollbar.set, font=("Consolas", 9))
        scrollbar.configure(command=device_list.yview)
        device_list.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        devices = []
        status_var = tk.StringVar(value="Đang đọc danh sách Discovery...")
        ttk.Label(body, textvariable=status_var, foreground="#555555").pack(anchor="w", pady=(6, 8))

        id_frame = ttk.Frame(body)
        id_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(id_frame, text="ID mới:").pack(side="left")
        ttk.Label(id_frame, text="robot-", font=("Segoe UI", 10, "bold")).pack(side="left", padx=(8, 0))
        suffix_var = tk.StringVar()
        suffix_entry = ttk.Entry(id_frame, textvariable=suffix_var, width=22)
        suffix_entry.pack(side="left", padx=(2, 0))
        ttk.Label(id_frame, text="Ví dụ: nhập 02 để tạo robot-02", foreground="#666666").pack(side="left", padx=10)

        def refresh_devices():
            nonlocal devices
            device_list.delete(0, "end")
            saved_keys = {
                (str(r.get("ip", "")), str(r.get("connection", r.get("network", "LAN"))).upper())
                for r in self.robots.list_robots()
            }
            devices = [d for d in self.discovery.list_devices()
                       if (str(d.get("ip", "")), str(d.get("connection", "LAN")).upper()) not in saved_keys]
            for device in devices:
                device_list.insert("end", "{} | {} | {} | user: {}".format(
                    device.get("connection", "LAN"), device.get("ip", "N/A"),
                    device.get("hostname") or device.get("id") or "Thiết bị",
                    device.get("user") or "robot"))
            if devices:
                preferred = next((i for i, d in enumerate(devices)
                                  if preselected and d.get("ip") == preselected.get("ip")
                                  and str(d.get("connection", "LAN")).upper() == str(preselected.get("connection", "LAN")).upper()), 0)
                device_list.selection_set(preferred)
                device_list.see(preferred)
                status_var.set(f"Đã tìm thấy {len(devices)} thiết bị khả dụng chưa được lưu.")
            else:
                status_var.set("Chưa có thiết bị mới. Hãy khởi động Discovery trên Windows và Pi, rồi nhấn Làm mới.")

        def save_selected():
            selection = device_list.curselection()
            if not selection:
                messagebox.showwarning("Thêm hồ sơ", "Hãy chọn một thiết bị Discovery đã nhận diện.", parent=win)
                return
            suffix = suffix_var.get().strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", suffix):
                messagebox.showwarning("ID Robot", "Chỉ nhập phần sau robot-, ví dụ 02 hoặc lab_01.", parent=win)
                suffix_entry.focus_set()
                return
            record_id = "robot-" + suffix
            if self.robots.get_robot(record_id):
                messagebox.showerror("ID Robot", f"ID {record_id} đã tồn tại. Hãy nhập ID khác.", parent=win)
                return
            device = devices[selection[0]]
            record = {
                "id": record_id,
                "hostname": device.get("hostname") or device.get("name") or "",
                "user": device.get("user") or "robot",
                "ip": device.get("ip") or device.get("address") or "",
                "connection": str(device.get("connection") or device.get("network") or "LAN").upper(),
                "enabled": True,
            }
            try:
                self.robots.upsert(record)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Hồ sơ Robot", str(exc), parent=win)
                return
            self.current_robot_id = record_id
            self._robot_menu()
            self.select_robot(record_id)
            self._refresh_setup_robot_choices()
            win.destroy()
            messagebox.showinfo("Hồ sơ Robot", f"Đã thêm {record_id} từ thiết bị Discovery tại {record['ip']}.", parent=self._setup_window)

        buttons = ttk.Frame(body)
        buttons.pack(fill="x", pady=(4, 0))
        ttk.Button(buttons, text="Làm mới Discovery", command=refresh_devices).pack(side="left")
        ttk.Button(buttons, text="Hủy", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Thêm thiết bị đã chọn", command=save_selected).pack(side="right", padx=8)
        refresh_devices()
        suffix_entry.focus_set()

    def edit_robot_profile(self):
        self._open_robot_profile_editor(self._selected_setup_robot())

    def _open_robot_profile_editor(self, robot=None, prefill=None):
        """Tạo/sửa hồ sơ; thiết bị Discovery mới được điền sẵn dữ liệu để xác nhận."""
        initial = robot or prefill or {}
        win = tk.Toplevel(self._setup_window)
        win.title("Thêm hồ sơ Robot" if robot is None else f"Sửa hồ sơ {robot.get('id')}")
        win.geometry("430x300")
        win.resizable(False, False)
        win.transient(self._setup_window)
        win.grab_set()
        body = ttk.Frame(win, padding=14)
        body.pack(fill="both", expand=True)
        fields = (
            ("ID", "id", ""),
            ("Hostname", "hostname", ""),
            ("User", "user", "robot"),
            ("IP", "ip", ""),
        )
        entries = {}
        for row, (label, key, default) in enumerate(fields):
            ttk.Label(body, text=label, width=12).grid(row=row, column=0, sticky="w", pady=5)
            entry = ttk.Entry(body, width=36)
            entry.grid(row=row, column=1, sticky="ew", pady=5)
            entry.insert(0, initial.get(key, default))
            if robot and key == "id":
                entry.configure(state="readonly")
            entries[key] = entry
        ttk.Label(body, text="Connection", width=12).grid(row=4, column=0, sticky="w", pady=5)
        connection = ttk.Combobox(body, state="readonly", values=("LAN", "WIFI", "4G", "VPN", "INTERNET"), width=33)
        connection.grid(row=4, column=1, sticky="ew", pady=5)
        connection.set(initial.get("connection", "LAN"))
        ttk.Label(body, text="Mỗi ID chỉ gắn một IP và một kiểu kết nối. Cùng Pi dùng LAN/Wi-Fi thì tạo hai ID.",
                  wraplength=390, foreground="#555555").grid(row=5, column=0, columnspan=2, sticky="w", pady=8)

        def save():
            record = {key: widget.get().strip() for key, widget in entries.items()}
            record.update(connection=connection.get(), enabled=True)
            if robot and robot.get("ssh_key"):
                record["ssh_key"] = robot["ssh_key"]
            try:
                self.robots.upsert(record)
            except (ValueError, OSError) as exc:
                messagebox.showerror("Hồ sơ Robot", str(exc), parent=win)
                return
            self.current_robot_id = record["id"]
            self._robot_menu()
            self.select_robot(record["id"])
            self._refresh_setup_robot_choices()
            messagebox.showinfo("Hồ sơ Robot", f"Đã lưu hồ sơ {record['id']}.", parent=win)
            win.destroy()

        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(buttons, text="Hủy", command=win.destroy).pack(side="right")
        ttk.Button(buttons, text="Lưu hồ sơ", command=save).pack(side="right", padx=6)
        body.columnconfigure(1, weight=1)

    def _refresh_setup_robot_choices(self):
        """Đồng bộ danh sách hồ sơ theo ID, không tự chọn IP mặc định."""
        if not hasattr(self, "setup_robot_combo"):
            return
        records = self.robots.list_robots()
        values = [
            "{} | {} | {} | {}".format(
                r.get("id", "N/A"), r.get("connection", "N/A"),
                r.get("ip", "Chưa có IP"), r.get("hostname", "N/A")
            )
            for r in records
        ]
        self._setup_robot_map = {value: r.get("id") for value, r in zip(values, records)}
        self.setup_robot_combo["values"] = values
        selected = next((v for v in values if self._setup_robot_map.get(v) == self.current_robot_id), "")
        if not selected and values:
            selected = values[0]
        self.setup_robot_var.set(selected)
        self._load_setup_robot_details()

    def _selected_setup_robot(self):
        robot_id = getattr(self, "_setup_robot_map", {}).get(
            self.setup_robot_var.get(), self.current_robot_id
        )
        return self.robots.get_robot(robot_id) if robot_id else None

    def _on_setup_robot_selected(self, _event=None):
        self._load_setup_robot_details()

    def _load_setup_robot_details(self):
        robot = self._selected_setup_robot()
        if not robot:
            self.setup_robot_details.set("Chưa có hồ sơ Robot. Hãy thêm hồ sơ trước khi thiết lập SSH.")
            self.setup_ssh_user.delete(0, "end")
            return
        self.setup_robot_details.set(
            "ID: {id}   |   Hostname: {hostname}   |   IP: {ip}   |   Kết nối: {connection}".format(
                id=robot.get("id", "N/A"),
                hostname=robot.get("hostname", "N/A"),
                ip=robot.get("ip", "Chưa có IP"),
                connection=robot.get("connection", "N/A"),
            )
        )
        self.setup_ssh_user.delete(0, "end")
        self.setup_ssh_user.insert(0, robot.get("user") or self.settings.get("ssh_user", "robot"))

    def _robot_ssh_key(self, robot):
        configured = (robot or {}).get("ssh_key")
        if configured:
            return os.path.expanduser(configured)
        # Giữ khóa cũ cho robot-01 để không làm gián đoạn cấu hình hiện tại.
        if (robot or {}).get("id") == "robot-01":
            return os.path.expanduser(self.settings.get("ssh_key", "~/.ssh/robot_backend_ed25519"))
        robot_id = re.sub(r"[^A-Za-z0-9_.-]", "_", (robot or {}).get("id", "robot"))
        return os.path.expanduser(f"~/.ssh/{robot_id}_ed25519")

    def _refresh_setup_python_status(self):
        python = self._python312()
        if python:
            self.setup_python_status.set(f"Đã có Python 3.12: {python}")
        else:
            self.setup_python_status.set("Chưa tìm thấy Python 3.12. Fix Now có thể tải và cài đặt.")

    def _python_launcher(self):
        """Tìm Python Launcher kể cả khi PATH của tiến trình chưa cập nhật."""
        candidates = [shutil.which("py")]
        windir = os.environ.get("WINDIR", r"C:\Windows")
        local = os.environ.get("LOCALAPPDATA", "")
        candidates.extend([
            os.path.join(windir, "py.exe"),
            os.path.join(local, "Programs", "Python", "Launcher", "py.exe"),
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Python Launcher", "py.exe"),
        ])
        return next((p for p in candidates if p and os.path.isfile(p)), None)

    def _python312(self):
        """Tìm đúng Python 3.12 bằng Launcher hoặc đường dẫn cài đặt phổ biến."""
        launcher = self._python_launcher()
        commands = []
        if launcher:
            commands.append([launcher, "-3.12", "-c", "import sys;print(sys.executable)"])
        if sys.version_info[:2] == (3, 12):
            commands.append([sys.executable, "-c", "import sys;print(sys.executable)"])
        for command in commands:
            try:
                p = subprocess.run(command, capture_output=True, text=True, timeout=8,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                path = p.stdout.strip()
                if p.returncode == 0 and path:
                    v = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=5,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if "Python 3.12." in (v.stdout + v.stderr):
                        return path
            except Exception:
                pass
        # Fallback kiểm tra các thư mục cài đặt mặc định.
        roots = [os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles", r"C:\Program Files")]
        for root in roots:
            for candidate in [os.path.join(root, "Programs", "Python", "Python312", "python.exe"),
                              os.path.join(root, "Python312", "python.exe")]:
                if os.path.isfile(candidate):
                    try:
                        v = subprocess.run([candidate, "--version"], capture_output=True, text=True, timeout=5,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        if "Python 3.12." in (v.stdout + v.stderr):
                            return candidate
                    except Exception:
                        pass
        return None

    def _backend_python(self):
        return os.path.join(self.settings["robot_root"], "robot_web_dashboard_backend", ".venv", "Scripts", "python.exe")

    def _backend_requirements(self):
        return os.path.join(self.settings["robot_root"], "robot_web_dashboard_backend", "requirements.txt")

    def _get_missing_backend_packages(self):
        """Kiểm tra thiếu package và sai phiên bản pin == trong requirements.txt."""
        python, req = self._backend_python(), self._backend_requirements()
        if not os.path.isfile(python):
            return None, f"Không tìm thấy Backend .venv: {python}"
        if not os.path.isfile(req):
            return None, f"Không tìm thấy requirements.txt: {req}"
        missing = []
        try:
            with open(req, encoding="utf-8") as stream:
                for raw in stream:
                    line = raw.strip()
                    if not line or line.startswith(("#", "-", "git+")):
                        continue
                    package = re.split(r"[<=>!~\[]", line, maxsplit=1)[0].strip()
                    if not package:
                        continue
                    p = subprocess.run([python, "-m", "pip", "show", package], capture_output=True,
                                       text=True, timeout=25, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if p.returncode:
                        missing.append(line)
                        continue
                    match = re.match(r"^[^=<>!~\[]+\s*==\s*([^;\s]+)", line)
                    if match:
                        installed = next((x.split(":", 1)[1].strip() for x in p.stdout.splitlines()
                                          if x.lower().startswith("version:")), "")
                        if installed != match.group(1).strip():
                            missing.append(line)
        except Exception as exc:
            return None, str(exc)
        return missing, None

    def _create_backend_venv(self, python312):
        """Tạo mới .venv bằng Python 3.12; giữ bản cũ làm backup nếu sai interpreter."""
        backend_dir = os.path.join(self.settings["robot_root"], "robot_web_dashboard_backend")
        venv_dir = os.path.join(backend_dir, ".venv")
        venv_python = os.path.join(venv_dir, "Scripts", "python.exe")
        if os.path.isfile(venv_python):
            try:
                check = subprocess.run([venv_python, "-c", "import sys;print(sys.version_info[:2])"],
                                       capture_output=True, text=True, timeout=8,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if check.returncode == 0 and "(3, 12)" in check.stdout:
                    return venv_python
            except Exception:
                pass
            backup = venv_dir + ".backup_" + time.strftime("%Y%m%d_%H%M%S")
            os.replace(venv_dir, backup)
        result = subprocess.run([python312, "-m", "venv", venv_dir], capture_output=True, text=True,
                                timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or not os.path.isfile(venv_python):
            raise RuntimeError("Không tạo được Backend .venv:\n" + (result.stderr or result.stdout)[-2500:])
        return venv_python

    def fix_now(self):
        """Cài Python 3.12 + Launcher nếu thiếu, tạo .venv và đồng bộ requirements."""
        if not messagebox.askyesno("Fix Now", "Fix Now sẽ kiểm tra Python 3.12, cài nếu thiếu, tạo/cập nhật Backend .venv và cài toàn bộ requirements. Tiếp tục?"):
            return
        def work():
            try:
                python312 = self._python312()
                if not python312 or not self._python_launcher():
                    # 3.12.10 là bản cuối của nhánh 3.12 còn Windows executable installer.
                    installer_url = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
                    installer = os.path.join(tempfile.gettempdir(), "python-3.12.10-amd64.exe")
                    urllib.request.urlretrieve(installer_url, installer)
                    args = [installer, "/quiet", "InstallAllUsers=0", "PrependPath=1",
                            "Include_launcher=1", "Include_pip=1", "Include_tcltk=1", "Include_test=0"]
                    install = subprocess.run(args, capture_output=True, text=True, timeout=900,
                                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    if install.returncode not in (0, 3010):
                        raise RuntimeError("Cài Python 3.12 thất bại. Mã: " + str(install.returncode) + "\n" + install.stderr[-1500:])
                    python312 = self._python312()
                    if not python312:
                        raise RuntimeError("Python installer đã chạy nhưng chưa tìm thấy Python 3.12. Có thể cần đăng xuất/đăng nhập lại để cập nhật Launcher.")
                    if not self._python_launcher():
                        raise RuntimeError("Python 3.12 đã có nhưng chưa tìm thấy Python Launcher (py.exe). Hãy kiểm tra lại cài đặt Launcher.")
                # Kiểm tra Tkinter của đúng Python 3.12.
                tkcheck = subprocess.run([python312, "-c", "import tkinter;print(tkinter.TkVersion)"],
                                         capture_output=True, text=True, timeout=15,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if tkcheck.returncode:
                    raise RuntimeError("Python 3.12 đã có nhưng Tkinter chưa hoạt động:\n" + tkcheck.stderr[-1200:])
                backend_python = self._create_backend_venv(python312)
                req = self._backend_requirements()
                if not os.path.isfile(req):
                    raise RuntimeError("Không tìm thấy requirements.txt: " + req)
                pip = subprocess.run([backend_python, "-m", "pip", "install", "--upgrade", "pip"],
                                     capture_output=True, text=True, timeout=300,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                install = subprocess.run([backend_python, "-m", "pip", "install", "-r", req],
                                         capture_output=True, text=True, timeout=1200,
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if install.returncode:
                    raise RuntimeError("Cài Backend packages thất bại:\n" + (install.stderr or install.stdout)[-3000:])
                consistency = subprocess.run([backend_python, "-m", "pip", "check"], capture_output=True,
                                             text=True, timeout=60,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                msg = ("ĐÃ HOÀN TẤT FIX NOW\n\nPython 3.12: " + python312 +
                       "\nTkinter: " + tkcheck.stdout.strip() +
                       "\nBackend .venv: " + backend_python +
                       "\nPackages: đã cài theo requirements.txt\nPip check: " +
                       (consistency.stdout or consistency.stderr).strip())
                ok = consistency.returncode == 0
            except Exception as exc:
                msg, ok = "Fix Now thất bại:\n\n" + str(exc), False
            def done():
                if hasattr(self, "setup_python_status"):
                    self._refresh_setup_python_status()
                (messagebox.showinfo if ok else messagebox.showerror)("Fix Now", msg)
                self.check_requirements(silent=True)
            self.window.after(0, done)
        threading.Thread(target=work, daemon=True, name="RobotFixNow").start()

    def check_requirements(self, silent=False):
        """Kiểm tra nền để giao diện không bị đứng khi đọc package và Firewall."""
        def work():
            lines = []
            try:
                python = self._python312()
                lines.append("Python 3.12: " + ("ĐẠT - " + python if python else "THIẾU"))
                launcher = self._python_launcher()
                lines.append("Python Launcher: " + ("ĐẠT - " + launcher if launcher else "THIẾU"))
                if python:
                    tkcheck = subprocess.run([python, "-c", "import tkinter;print(tkinter.TkVersion)"],
                                             capture_output=True, text=True, timeout=10,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                    lines.append("Tkinter: " + ("ĐẠT - v" + tkcheck.stdout.strip() if tkcheck.returncode == 0 else "THIẾU"))
                else:
                    lines.append("Tkinter: Chưa thể kiểm tra")
                missing, error = self._get_missing_backend_packages()
                if error:
                    lines.extend(["", "Backend packages: LỖI", error])
                elif missing:
                    lines.extend(["", "Backend packages: CHƯA ĐẠT", *["  - " + x for x in missing]])
                else:
                    lines.extend(["", "Backend packages: ĐẠT - Tất cả package đúng phiên bản pin."])
                frontend = os.path.join(self.settings["robot_root"], "robot_web_dashboard_frontend", "index.html")
                lines.extend(["", "Frontend: " + ("ĐẠT" if os.path.isfile(frontend) else "THIẾU index.html")])
                fw_ok, fw_text = self._firewall_status()
                lines.extend(["", "Windows Firewall: " + ("ĐẠT" if fw_ok else "CẦN SỬA"), fw_text])
            except Exception as exc:
                lines.extend(["", "Lỗi kiểm tra: " + str(exc)])
            if not silent:
                self.window.after(0, lambda result="\n".join(lines): self._show_text(
                    "Kết quả kiểm tra Requirements", result, height=24))
        threading.Thread(target=work, daemon=True, name="RobotRequirementsCheck").start()

    def fix_manual(self):
        """Sinh lệnh PowerShell đầy đủ cho Python venv và requirements."""
        python = self._python312()
        req = self._backend_requirements()
        backend_python = self._backend_python()
        lines = ["LỆNH POWERSHELL FIX MANUAL", "=" * 64, ""]
        if not python:
            lines.extend(["# Python 3.12 chưa được cài. Dùng Fix Now để cài tự động.", ""])
        if not os.path.isfile(backend_python):
            if python:
                venv = os.path.dirname(os.path.dirname(backend_python))
                lines.extend([f'& "{python}" -m venv "{venv}"', ""])
            else:
                lines.extend(["# Cài Python 3.12 trước, sau đó tạo Backend .venv.", ""])
        if os.path.isfile(req) and os.path.isfile(backend_python):
            lines.extend([f'& "{backend_python}" -m pip install --upgrade pip',
                          f'& "{backend_python}" -m pip install -r "{req}"',
                          f'& "{backend_python}" -m pip check'])
        else:
            lines.append("# Kiểm tra đường dẫn requirements.txt và tạo .venv trước khi cài package.")
        self._show_text("Fix Manual - PowerShell", "\n".join(lines), height=18)

    def _firewall_status(self):
        """Kiểm tra rule theo đúng DisplayName, protocol, port và Private profile."""
        ps = r'''
$specs = @(
  @{Name='Robot Server Manager - Discovery UDP 37020'; Protocol='UDP'; Port='37020'},
  @{Name='Robot Server Manager - Backend TCP 8001'; Protocol='TCP'; Port='8001'},
  @{Name='Robot Server Manager - Frontend TCP 8090'; Protocol='TCP'; Port='8090'},
  @{Name='Robot Server Manager - MediaMTX RTSP TCP 8554'; Protocol='TCP'; Port='8554'},
  @{Name='Robot Server Manager - MediaMTX HLS TCP 8888'; Protocol='TCP'; Port='8888'},
  @{Name='Robot Server Manager - MediaMTX WebRTC TCP 8889'; Protocol='TCP'; Port='8889'}
)
$missing = @()
foreach ($s in $specs) {
  $found = $false
  $rules = Get-NetFirewallRule -DisplayName $s.Name -ErrorAction SilentlyContinue | Where-Object {$_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and ($_.Profile.ToString() -match 'Private')}
  foreach ($r in $rules) {
    $f = $r | Get-NetFirewallPortFilter
    if ($f.Protocol.ToString() -eq $s.Protocol -and $f.LocalPort.ToString() -eq $s.Port) {$found = $true}
  }
  if (!$found) {$missing += ($s.Name + ' [' + $s.Protocol + ' ' + $s.Port + ']')}
}
if ($missing.Count -eq 0) { 'OK|Tất cả 6 quy tắc Private đã đúng.' } else { 'MISSING|' + ($missing -join '; ') }
'''
        try:
            p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                               capture_output=True, text=True, timeout=25,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            output = (p.stdout or p.stderr).strip()
            if p.returncode == 0 and output.startswith("OK|"):
                return True, output.split("|", 1)[1]
            if p.returncode == 0 and output.startswith("MISSING|"):
                return False, output.split("|", 1)[1]
            return False, output or "Không đọc được trạng thái Firewall. Có thể Windows Firewall cmdlets không khả dụng."
        except Exception as exc:
            return False, str(exc)

    def check_firewall(self, silent=False):
        """Kiểm tra Firewall trên luồng nền, không làm treo cửa sổ."""
        if hasattr(self, "setup_firewall_status"):
            self.setup_firewall_status.set("Đang kiểm tra Firewall...")
        def work():
            ok, details = self._firewall_status()
            def done():
                if hasattr(self, "setup_firewall_status"):
                    self.setup_firewall_status.set(("ĐẠT: " if ok else "CẦN SỬA: ") + details)
                if not silent:
                    (messagebox.showinfo if ok else messagebox.showwarning)("Check Firewall", details)
            self.window.after(0, done)
        threading.Thread(target=work, daemon=True, name="RobotFirewallCheck").start()
        return None

    def fix_firewall(self):
        """Tạo/sửa 6 quy tắc inbound cho Private Profile bằng PowerShell nâng quyền."""
        if not messagebox.askyesno("Fix Firewall", "Sẽ tạo hoặc thay thế 6 quy tắc inbound cho mạng Private (UDP 37020 và TCP 8001, 8090, 8554, 8888, 8889). Windows sẽ hiện hộp thoại UAC. Tiếp tục?"):
            return
        script = r'''
$ErrorActionPreference = 'Stop'
$specs = @(
  @{Name='Robot Server Manager - Discovery UDP 37020'; Protocol='UDP'; Port='37020'},
  @{Name='Robot Server Manager - Backend TCP 8001'; Protocol='TCP'; Port='8001'},
  @{Name='Robot Server Manager - Frontend TCP 8090'; Protocol='TCP'; Port='8090'},
  @{Name='Robot Server Manager - MediaMTX RTSP TCP 8554'; Protocol='TCP'; Port='8554'},
  @{Name='Robot Server Manager - MediaMTX HLS TCP 8888'; Protocol='TCP'; Port='8888'},
  @{Name='Robot Server Manager - MediaMTX WebRTC TCP 8889'; Protocol='TCP'; Port='8889'}
)
foreach ($s in $specs) {
  Get-NetFirewallRule -DisplayName $s.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
  New-NetFirewallRule -DisplayName $s.Name -Direction Inbound -Action Allow -Enabled True -Profile Private -Protocol $s.Protocol -LocalPort $s.Port | Out-Null
}
'FIREWALL_FIXED'
'''
        def work():
            temp = None
            try:
                fd, temp = tempfile.mkstemp(prefix="robot_firewall_", suffix=".ps1", text=True)
                with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
                    f.write(script)
                escaped = temp.replace("'", "''")
                command = "$argLine='-NoProfile -ExecutionPolicy Bypass -File \"" + escaped + "\"'; $p=Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -PassThru -ArgumentList $argLine; exit $p.ExitCode"
                p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                                   capture_output=True, text=True, timeout=180,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if p.returncode != 0:
                    raise RuntimeError("Không hoàn tất được thao tác Firewall. Có thể đã hủy UAC.\n" + (p.stderr or p.stdout)[-1500:])
                ok, details = self._firewall_status()
                msg = "Đã cấu hình Firewall.\n" + details if ok else "Đã chạy lệnh sửa nhưng kiểm tra lại chưa đạt:\n" + details
                self.window.after(0, lambda: self._firewall_done(ok, msg))
            except Exception as exc:
                self.window.after(0, lambda e=str(exc): messagebox.showerror("Fix Firewall", e))
            finally:
                if temp and os.path.exists(temp):
                    try: os.remove(temp)
                    except OSError: pass
        threading.Thread(target=work, daemon=True, name="RobotFirewallFix").start()

    def _firewall_done(self, ok, msg):
        if hasattr(self, "setup_firewall_status"):
            self.check_firewall(silent=True)
        (messagebox.showinfo if ok else messagebox.showwarning)("Fix Firewall", msg)

    def _ensure_paramiko(self, python):
        probe = subprocess.run([python, "-c", "import paramiko"], capture_output=True, text=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if probe.returncode == 0:
            return
        install = subprocess.run([python, "-m", "pip", "install", "--user", "paramiko"],
                                 capture_output=True, text=True, timeout=600,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if install.returncode:
            raise RuntimeError("Không cài được thư viện SSH hỗ trợ lần thiết lập đầu:\n" + (install.stderr or install.stdout)[-2000:])

    def setup_ssh_key(self):
        """Dùng mật khẩu một lần để cài public key; không lưu mật khẩu."""
        robot = self._selected_setup_robot()
        if not robot:
            messagebox.showwarning("SSH Setup", "Hãy chọn hồ sơ Robot trước.")
            return
        host = robot.get("ip")
        if not host:
            messagebox.showwarning("SSH Setup", "Robot được chọn chưa có IP. Hãy chờ Discovery cập nhật hồ sơ Robot rồi thử lại.")
            return
        user = self.setup_ssh_user.get().strip() if hasattr(self, "setup_ssh_user") else (robot.get("user") or "robot")
        password = self.setup_ssh_password.get() if hasattr(self, "setup_ssh_password") else ""
        if not user or not password:
            messagebox.showwarning("SSH Setup", "Hãy nhập SSH username và mật khẩu Pi.")
            return
        if not messagebox.askyesno("Thiết lập SSH", f"Sẽ kết nối tới {user}@{host}, tạo khóa Ed25519 trên Windows và thêm public key vào authorized_keys của Pi. Tiếp tục?"):
            return
        if hasattr(self, "setup_ssh_password"):
            self.setup_ssh_password.delete(0, "end")
        if hasattr(self, "setup_ssh_status"):
            self.setup_ssh_status.set("Đang tạo khóa và thiết lập SSH...")
        python = self._python312()
        if not python:
            messagebox.showwarning("SSH Setup", "Cần cài Python 3.12 trước. Hãy chạy Fix Now rồi thử lại.")
            return
        key_path = self._robot_ssh_key(robot)
        env = os.environ.copy()
        env["ROBOT_SSH_HOST"] = host
        env["ROBOT_SSH_USER"] = user
        env["ROBOT_SSH_PASSWORD"] = password
        env["ROBOT_SSH_KEY"] = key_path
        helper = r'''import os, sys, pathlib, paramiko
host=os.environ['ROBOT_SSH_HOST']; user=os.environ['ROBOT_SSH_USER']; password=os.environ['ROBOT_SSH_PASSWORD']; key_path=pathlib.Path(os.environ['ROBOT_SSH_KEY']).expanduser()
key_path.parent.mkdir(parents=True, exist_ok=True)
if key_path.exists():
    key=paramiko.Ed25519Key.from_private_key_file(str(key_path))
else:
    key=paramiko.Ed25519Key.generate(); key.write_private_key_file(str(key_path))
try: os.chmod(key_path, 0o600)
except OSError: pass
public=key.get_name()+' '+key.get_base64()
client=paramiko.SSHClient(); client.load_system_host_keys(); client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(hostname=host, username=user, password=password, timeout=12, auth_timeout=15, banner_timeout=15, look_for_keys=False, allow_agent=False)
client.exec_command('mkdir -p ~/.ssh && chmod 700 ~/.ssh')
sftp=client.open_sftp(); remote='.ssh/authorized_keys'
try:
    with sftp.file(remote, 'r') as f: old=f.read().decode('utf-8', 'replace')
except IOError: old=''
if public not in old:
    with sftp.file(remote, 'a') as f: f.write((public+'\n').encode())
sftp.chmod(remote, 0o600); sftp.close(); client.close()
# Xác thực lại chỉ bằng private key, không dùng mật khẩu.
client=paramiko.SSHClient(); client.load_system_host_keys(); client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(hostname=host, username=user, pkey=key, timeout=12, auth_timeout=15, banner_timeout=15, look_for_keys=False, allow_agent=False)
stdin, stdout, stderr=client.exec_command('printf ROBOT_SSH_KEY_OK'); result=stdout.read().decode().strip(); client.close()
if result!='ROBOT_SSH_KEY_OK': raise RuntimeError('Không xác thực lại được bằng khóa SSH.')
print('ROBOT_SSH_SETUP_OK')
'''
        def work():
            tmp = None
            try:
                self._ensure_paramiko(python)
                fd, tmp = tempfile.mkstemp(prefix="robot_ssh_setup_", suffix=".py", text=True)
                with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(helper)
                p = subprocess.run([python, tmp], env=env, capture_output=True, text=True, timeout=240,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if p.returncode:
                    raise RuntimeError((p.stderr or p.stdout)[-3000:] or "SSH setup failed")
                # Giới hạn quyền đọc khóa riêng cho tài khoản Windows hiện tại.
                try:
                    account = os.environ.get("USERDOMAIN", "") + "\\" + os.environ.get("USERNAME", "")
                    subprocess.run(["icacls", key_path, "/inheritance:r", "/grant:r", account + ":F"],
                                   capture_output=True, text=True, timeout=15,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except Exception:
                    pass
                robot["user"] = user
                robot["ssh_key"] = key_path
                self.robots.upsert(robot)
                msg = f"Thiết lập SSH thành công với {user}@{host}.\nKhóa riêng: {key_path}\nĐã kiểm tra đăng nhập bằng khóa, không dùng lại mật khẩu."
                self.window.after(0, lambda: self._ssh_setup_done(True, msg))
            except Exception as exc:
                self.window.after(0, lambda e=str(exc): self._ssh_setup_done(False, e))
            finally:
                env.pop("ROBOT_SSH_PASSWORD", None)
                if tmp and os.path.exists(tmp):
                    try: os.remove(tmp)
                    except OSError: pass
        threading.Thread(target=work, daemon=True, name="RobotSSHSetup").start()

    def _ssh_setup_done(self, ok, msg):
        if hasattr(self, "setup_ssh_status"):
            self.setup_ssh_status.set("SSH đã sẵn sàng." if ok else "Thiết lập SSH thất bại.")
        (messagebox.showinfo if ok else messagebox.showerror)("SSH Setup", msg)

    def open_ssh(self):
        robot = self.robots.get_robot(self.current_robot_id) if self.current_robot_id else None
        if not robot:
            messagebox.showwarning("SSH", "Hãy chọn Robot trước.")
            return
        ip = robot.get("ip")
        user = robot.get("user") or self.settings.get("ssh_user", "robot")
        if not ip:
            messagebox.showwarning("SSH", "Hồ sơ Robot chưa có địa chỉ IP.")
            return
        # Nếu đã có khóa riêng của hồ sơ thì dùng khóa đó. Nếu chưa có, cho phép
        # OpenSSH thử khóa mặc định/ssh-agent và hỏi mật khẩu tương tác thay vì
        # BatchMode=yes (chế độ này chặn đăng nhập bằng mật khẩu).
        key = self._robot_ssh_key(robot)
        ssh_parts = ["ssh", "-o", "ConnectTimeout=8", "-o", "BatchMode=no"]
        if os.path.isfile(key):
            ssh_parts.extend(["-i", key])
        ssh_parts.append(f"{user}@{ip}")
        command = " ".join('"' + part.replace('"', '\"') + '"' if any(ch.isspace() for ch in part) else part
                           for part in ssh_parts)
        subprocess.Popen(["powershell.exe", "-NoExit", "-Command", command])


def main():
    global root
    root = tk.Tk()
    if PAGE_DIR not in sys.path:
        sys.path.insert(0, PAGE_DIR)
    ManagerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()