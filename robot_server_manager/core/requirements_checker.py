
import json
import os
import ast
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional


# ============================================================
# ROBOT SERVER MANAGER - REQUIREMENTS CHECKER
# Version: 0.1.0
# Read-only environment inspection
# ============================================================

ROBOT_ROOT = Path(r"D:\robot")

BACKEND_DIR = ROBOT_ROOT / "robot_web_dashboard_backend"
FRONTEND_DIR = ROBOT_ROOT / "robot_web_dashboard_frontend"
MEDIAMTX_DIR = ROBOT_ROOT / "mediamtx"

BACKEND_REQUIREMENTS = BACKEND_DIR / "requirements.txt"
DISCOVERY_CONFIG = BACKEND_DIR / "discovery" / "discovery_config.py"
BACKEND_VENV_PYTHON = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"

MEDIAMTX_EXE = MEDIAMTX_DIR / "mediamtx.exe"
MEDIAMTX_CONFIG = MEDIAMTX_DIR / "mediamtx.yml"

SSH_KEY = Path.home() / ".ssh" / "robot_backend_ed25519"

EXPECTED_MEDIAMTX_VERSION = "1.21.4"
EXPECTED_PYTHON_MAJOR_MINOR = (3, 12)

# TCP_PORTS = {
#     "Backend API": 8001,
#     "Frontend HTTP": 8090,
#     "MediaMTX RTSP": 8554,
#     "MediaMTX HLS": 8888,
#     "MediaMTX WebRTC": 8889,
# }

# UDP_DISCOVERY_PORT = 37020

# EXPECTED_TCP_PROCESSES = {
#     8001: ("python.exe", "uvicorn"),
#     8090: ("python.exe", "http.server"),
#     8554: ("mediamtx.exe", "mediamtx"),
#     8888: ("mediamtx.exe", "mediamtx"),
#     8889: ("mediamtx.exe", "mediamtx"),
# }

# EXPECTED_UDP_PROCESS = ("python.exe", "discovery.discovery_server")

STATUS_OK = "OK"
STATUS_MISSING = "MISSING"
STATUS_INCOMPATIBLE = "INCOMPATIBLE"
STATUS_WARNING = "WARNING"


@dataclass
class CheckResult:
    category: str
    name: str
    status: str
    message: str
    details: Optional[str] = None


class RequirementsChecker:

    def __init__(self):
        self.results = []

    def add(self, category, name, status, message, details=None):
        self.results.append(
            CheckResult(
                category=category,
                name=name,
                status=status,
                message=message,
                details=details,
            )
        )

    # --------------------------------------------------------
    # Dynamic configuration
    # --------------------------------------------------------

    def read_discovery_config(self):
        if not DISCOVERY_CONFIG.exists():
            return None, None

        try:
            source = DISCOVERY_CONFIG.read_text(encoding="utf-8")
            tree = ast.parse(source)

            discovery_port = None
            server_services = None

            for node in tree.body:
                if isinstance(node, ast.Assign):
                    targets = node.targets
                elif isinstance(node, ast.AnnAssign):
                    targets = [node.target]
                else:
                    continue

                for target in targets:
                    if not isinstance(target, ast.Name):
                        continue

                    if target.id == "DISCOVERY_PORT":
                        discovery_port = ast.literal_eval(node.value)

                    elif target.id == "SERVER_SERVICES":
                        server_services = ast.literal_eval(node.value)

            if not isinstance(discovery_port, int):
                return None, None

            if not isinstance(server_services, dict):
                return None, None

            return discovery_port, server_services

        except Exception:
            return None, None


    def check_discovery_config(self):
        discovery_port, services = self.read_discovery_config()

        if discovery_port is None or services is None:
            self.add(
                "Configuration",
                "Discovery Configuration",
                STATUS_MISSING,
                "Cannot read DISCOVERY_PORT or SERVER_SERVICES.",
                str(DISCOVERY_CONFIG),
            )
            return

        self.add(
            "Configuration",
            "Discovery UDP Port",
            STATUS_OK,
            str(discovery_port),
        )

        for service, port in services.items():
            valid = isinstance(port, int) and 1 <= port <= 65535

            self.add(
                "Configuration",
                f"Discovery Service: {service}",
                STATUS_OK if valid else STATUS_INCOMPATIBLE,
                str(port),
            )


    def check_application_config(self):
        _, services = self.read_discovery_config()

        if services is None:
            self.add(
                "Configuration",
                "Application Configuration",
                STATUS_MISSING,
                "Cannot read Discovery services configuration.",
                str(DISCOVERY_CONFIG),
            )
            return

        checks = [
            (
                "Frontend Backend URL",
                BACKEND_DIR.parent / "robot_web_dashboard_frontend" / "js" / "app.js",
                r"BACKEND_URL\s*=\s*`http://\$\{SERVER_HOST\}:(\d+)`",
                "api",
            ),
            (
                "Frontend WebRTC URL",
                BACKEND_DIR.parent / "robot_web_dashboard_frontend" / "js" / "app.js",
                r"STREAM_URL\s*=\s*`http://\$\{SERVER_HOST\}:(\d+)/camera`",
                "webrtc",
            ),
            (
                "Backend CORS Port",
                BACKEND_DIR / "app" / "main.py",
                r'allow_origin_regex\s*=\s*r".*:(\d+)\$"',
                "dashboard",
            ),
        ]

        for name, file_path, pattern, service in checks:
            if service not in services:
                self.add(
                    "Configuration",
                    name,
                    STATUS_WARNING,
                    f"Discovery service '{service}' is missing.",
                    str(file_path),
                )
                continue

            if not file_path.exists():
                self.add(
                    "Configuration",
                    name,
                    STATUS_MISSING,
                    "Application configuration file not found.",
                    str(file_path),
                )
                continue

            try:
                content = file_path.read_text(encoding="utf-8")
                match = re.search(pattern, content)

                if not match:
                    self.add(
                        "Configuration",
                        name,
                        STATUS_WARNING,
                        "Cannot identify the configured port.",
                        str(file_path),
                    )
                    continue

                actual_port = int(match.group(1))
                expected_port = services[service]

                if actual_port == expected_port:
                    self.add(
                        "Configuration",
                        name,
                        STATUS_OK,
                        "Application and Discovery ports match.",
                        f"Port: {actual_port}",
                    )
                else:
                    self.add(
                        "Configuration",
                        name,
                        STATUS_WARNING,
                        "Application and Discovery ports do not match.",
                        f"Application: {actual_port}; Discovery: {expected_port}",
                    )

            except Exception as exc:
                self.add(
                    "Configuration",
                    name,
                    STATUS_WARNING,
                    "Cannot inspect application configuration.",
                    str(exc),
                )



    # --------------------------------------------------------
    # Windows environment
    # --------------------------------------------------------

    def check_windows(self):
        self.add(
            "Operating System",
            "Windows",
            STATUS_OK if os.name == "nt" else STATUS_INCOMPATIBLE,
            platform.platform(),
            f"Architecture: {platform.machine()}",
        )

        if sys.maxsize > 2**32:
            self.add(
                "Operating System",
                "64-bit Python",
                STATUS_OK,
                "Python is running in 64-bit mode.",
            )
        else:
            self.add(
                "Operating System",
                "64-bit Python",
                STATUS_INCOMPATIBLE,
                "A 64-bit Python interpreter is required.",
            )

    # --------------------------------------------------------
    # Python
    # --------------------------------------------------------

    def check_python(self):
        # Chỉ yêu cầu Python 3.12; không đánh giá hoặc yêu cầu gỡ các phiên bản khác.
        launcher = shutil.which("py")
        candidates = []
        if launcher:
            candidates.append([launcher, "-3.12", "-c", "import sys; print(sys.executable)"])
        if sys.version_info[:2] == (3, 12):
            candidates.append([sys.executable, "-c", "import sys; print(sys.executable)"])
        python312 = None
        for command in candidates:
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
                candidate = result.stdout.strip()
                if result.returncode == 0 and candidate:
                    version = subprocess.run([candidate, "--version"], capture_output=True,
                                             text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
                    if "Python 3.12." in (version.stdout + version.stderr):
                        python312 = candidate
                        break
            except Exception:
                continue
        self.add("Python", "Python 3.12",
                 STATUS_OK if python312 else STATUS_MISSING,
                 python312 or "Chưa cài Python 3.12.")


    # --------------------------------------------------------
    # Tkinter
    # --------------------------------------------------------

    def check_tkinter(self):
        if not sys.executable:
            return

        try:
            output = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import tkinter; print(tkinter.TkVersion)",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            if output.returncode == 0:
                self.add(
                    "GUI",
                    "Tkinter",
                    STATUS_OK,
                    f"Tkinter {output.stdout.strip()}",
                )
            else:
                self.add(
                    "GUI",
                    "Tkinter",
                    STATUS_MISSING,
                    output.stderr.strip(),
                )

        except Exception as exc:
            self.add(
                "GUI",
                "Tkinter",
                STATUS_WARNING,
                str(exc),
            )

    # --------------------------------------------------------
    # Backend
    # --------------------------------------------------------

    def check_backend(self):
        required_files = [
            BACKEND_REQUIREMENTS,
            BACKEND_VENV_PYTHON,
            BACKEND_DIR / "app" / "main.py",
            BACKEND_DIR / "discovery" / "discovery_server.py",
            BACKEND_DIR / "discovery" / "device_registry.py",
            BACKEND_DIR / "discovery" / "connection_manager.py",
            BACKEND_DIR / "discovery" / "discovery_config.py",
            BACKEND_DIR / "config" / "discovery_state.json",
        ]

        for file_path in required_files:
            self.add(
                "Backend",
                str(file_path.relative_to(BACKEND_DIR)),
                STATUS_OK if file_path.is_file() else STATUS_MISSING,
                "File found." if file_path.is_file() else "Required file is missing.",
            )

        if BACKEND_REQUIREMENTS.is_file():
            try:
                packages = [
                    line.strip()
                    for line in BACKEND_REQUIREMENTS.read_text(
                        encoding="utf-8"
                    ).splitlines()
                    if line.strip()
                    and not line.strip().startswith("#")
                    and not line.strip().startswith("-")
                ]

                self.add(
                    "Backend",
                    "requirements.txt",
                    STATUS_OK,
                    f"Found {len(packages)} dependency entries.",
                )

                if BACKEND_VENV_PYTHON.exists():
                    output = subprocess.run(
                        [
                            str(BACKEND_VENV_PYTHON),
                            "-m",
                            "pip",
                            "check",
                        ],
                        capture_output=True,
                        text=True,
                        timeout=30,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                    )

                    self.add(
                        "Backend",
                        "Installed Package Consistency",
                        STATUS_OK if output.returncode == 0 else STATUS_WARNING,
                        (output.stdout or output.stderr).strip(),
                    )

            except Exception as exc:
                self.add(
                    "Backend",
                    "Dependency Inspection",
                    STATUS_WARNING,
                    str(exc),
                )

    # --------------------------------------------------------
    # Frontend
    # --------------------------------------------------------

    def check_frontend(self):
        required_files = [
            FRONTEND_DIR / "index.html",
            FRONTEND_DIR / "js" / "app.js",
            FRONTEND_DIR / "css" / "style.css",
            FRONTEND_DIR / "assets" / "images" / "robot-logo.png",
            FRONTEND_DIR / "assets" / "images" / "robot-logo2.png",
        ]

        for file_path in required_files:
            self.add(
                "Frontend",
                str(file_path.relative_to(FRONTEND_DIR)),
                STATUS_OK if file_path.is_file() else STATUS_MISSING,
                "File found." if file_path.is_file() else "Required file is missing.",
            )

        self.add(
            "Frontend",
            "HTTP Server Module",
            STATUS_OK if shutil.which("python") else STATUS_WARNING,
            "Python command available." if shutil.which("python") else "Python command not found in PATH.",
        )

    # --------------------------------------------------------
    # MediaMTX
    # --------------------------------------------------------

    def check_mediamtx(self):
        for file_path in [MEDIAMTX_EXE, MEDIAMTX_CONFIG]:
            self.add(
                "MediaMTX",
                file_path.name,
                STATUS_OK if file_path.is_file() else STATUS_MISSING,
                "File found." if file_path.is_file() else "Required file is missing.",
            )

        if MEDIAMTX_EXE.exists():
            try:
                output = subprocess.run(
                    [str(MEDIAMTX_EXE), "--version"],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )

                version = (output.stdout or output.stderr).strip()

                match = re.search(r"v?(\d+\.\d+\.\d+)", version)
                detected = match.group(1) if match else None

                status = (
                    STATUS_OK
                    if detected == EXPECTED_MEDIAMTX_VERSION
                    else STATUS_WARNING
                )

                self.add(
                    "MediaMTX",
                    "Version",
                    status,
                    version,
                    f"Expected baseline: {EXPECTED_MEDIAMTX_VERSION}",
                )

            except Exception as exc:
                self.add(
                    "MediaMTX",
                    "Version",
                    STATUS_WARNING,
                    str(exc),
                )

    # --------------------------------------------------------
    # Network ports
    # --------------------------------------------------------

    def get_windows_endpoints(self):
        script = r"""
$tcp = @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Select-Object @{n='Protocol';e={'TCP'}}, LocalAddress, LocalPort, OwningProcess)
$udp = @(Get-NetUDPEndpoint -ErrorAction Stop | Select-Object @{n='Protocol';e={'UDP'}}, LocalAddress, LocalPort, OwningProcess)

$ids = @($tcp.OwningProcess + $udp.OwningProcess | Sort-Object -Unique)

$procs = @(Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object { $ids -contains $_.ProcessId } | Select-Object ProcessId, ParentProcessId, Name, ExecutablePath, CommandLine)

@{endpoints=@($tcp + $udp); processes=$procs} | ConvertTo-Json -Depth 5 -Compress
"""

        try:
            output = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-Command",
                    script,
                ],
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            if output.returncode != 0:
                return None, output.stderr.strip()

            data = json.loads(output.stdout)

            endpoints = data.get("endpoints", [])
            processes = data.get("processes", [])

            if isinstance(endpoints, dict):
                endpoints = [endpoints]

            if isinstance(processes, dict):
                processes = [processes]

            process_map = {
                int(proc["ProcessId"]): proc
                for proc in processes
                if proc.get("ProcessId") is not None
            }

            return (endpoints, process_map), None

        except Exception as exc:
            return None, str(exc)



    def check_tcp_ports(self):
        result, error = self.get_windows_endpoints()

        if result is None:
            self.add(
                "Network",
                "TCP Endpoint Inspection",
                STATUS_WARNING,
                "Cannot inspect Windows TCP endpoints.",
                error,
            )
            return

        endpoints, processes = result
        _, services = self.read_discovery_config()

        if not isinstance(services, dict):
            self.add(
                "Network",
                "TCP Endpoint Inspection",
                STATUS_WARNING,
                "Cannot read expected service ports from Discovery configuration.",
            )
            return

        mediamtx_ports = {}

        try:
            if MEDIAMTX_CONFIG.is_file():
                config_text = MEDIAMTX_CONFIG.read_text(encoding="utf-8")

                for key, service in (
                    ("rtspAddress", "rtsp"),
                    ("hlsAddress", "hls"),
                    ("webrtcAddress", "webrtc"),
                ):
                    match = re.search(
                        rf"^\s*{key}\s*:\s*['\"]?:([0-9]+)",
                        config_text,
                        re.MULTILINE,
                    )
                    if match:
                        mediamtx_ports[service] = int(match.group(1))
        except Exception as exc:
            self.add(
                "Configuration",
                "MediaMTX Port Configuration",
                STATUS_WARNING,
                "Cannot read MediaMTX port configuration.",
                str(exc),
            )

        for service in ("rtsp", "hls", "webrtc"):
            discovery_value = services.get(service)
            mediamtx_value = mediamtx_ports.get(service)

            if mediamtx_value is None:
                self.add(
                    "Configuration",
                    f"MediaMTX {service.upper()} Port",
                    STATUS_WARNING,
                    "Port is missing from MediaMTX configuration.",
                    str(MEDIAMTX_CONFIG),
                )
            elif discovery_value != mediamtx_value:
                self.add(
                    "Configuration",
                    f"MediaMTX {service.upper()} Port",
                    STATUS_WARNING,
                    "MediaMTX and Discovery ports do not match.",
                    f"Discovery: {discovery_value}; MediaMTX: {mediamtx_value}",
                )
            else:
                self.add(
                    "Configuration",
                    f"MediaMTX {service.upper()} Port",
                    STATUS_OK,
                    "MediaMTX and Discovery ports match.",
                    f"Port: {mediamtx_value}",
                )

        expected = {
            "api": ("python.exe", "uvicorn"),
            "dashboard": ("python.exe", "http.server"),
            "rtsp": ("mediamtx.exe", "mediamtx"),
            "hls": ("mediamtx.exe", "mediamtx"),
            "webrtc": ("mediamtx.exe", "mediamtx"),
        }

        tcp_endpoints = {}

        for endpoint in endpoints:
            if endpoint.get("Protocol") != "TCP":
                continue

            port = int(endpoint["LocalPort"])
            tcp_endpoints.setdefault(port, []).append(endpoint)

        for service, port in services.items():
            if service not in expected:
                continue

            actual_port = mediamtx_ports.get(service, port) if service in mediamtx_ports else port
            process_name, command_hint = expected[service]

            owners = tcp_endpoints.get(actual_port, [])

            if not owners:
                self.add(
                    "Network",
                    f"TCP {service}",
                    STATUS_WARNING,
                    "Expected service is not listening.",
                    f"Configured port: {actual_port}",
                )
                continue

            for owner in owners:
                pid = int(owner["OwningProcess"])
                proc = processes.get(pid, {})
                name = (proc.get("Name") or "").lower()
                command = (proc.get("CommandLine") or "").lower()
                executable = (proc.get("ExecutablePath") or "").lower()

                is_expected = (
                    name == process_name
                    and command_hint in (name + " " + command + " " + executable)
                )

                self.add(
                    "Network",
                    f"TCP {service}",
                    STATUS_OK if is_expected else STATUS_WARNING,
                    (
                        "Expected Robot service is listening."
                        if is_expected
                        else "Port is occupied by an unexpected process."
                    ),
                    f"Port: {actual_port}; PID: {pid}; Process: {name}; Command: {command}",
                )

    def check_udp_discovery(self):
        result, error = self.get_windows_endpoints()

        if result is None:
            self.add(
                "Network",
                "Discovery UDP",
                STATUS_WARNING,
                "Cannot inspect Windows UDP endpoints.",
                error,
            )
            return

        endpoints, processes = result
        discovery_port, _ = self.read_discovery_config()

        if discovery_port is None:
            self.add(
                "Network",
                "Discovery UDP",
                STATUS_WARNING,
                "Cannot read Discovery UDP port.",
                str(DISCOVERY_CONFIG),
            )
            return

        owners = [
            endpoint for endpoint in endpoints
            if endpoint.get("Protocol") == "UDP"
            and int(endpoint["LocalPort"]) == discovery_port
        ]

        if not owners:
            self.add(
                "Network",
                "Discovery UDP",
                STATUS_WARNING,
                "Discovery Server is not listening.",
                f"UDP port: {discovery_port}",
            )
            return

        for owner in owners:
            pid = int(owner["OwningProcess"])
            proc = processes.get(pid, {})

            name = (proc.get("Name") or "").lower()
            command = (proc.get("CommandLine") or "").lower()
            executable = (proc.get("ExecutablePath") or "").lower()

            is_expected = (
                name == "python.exe"
                and "discovery.discovery_server" in (
                    name + " " + command + " " + executable
                )
            )

            self.add(
                "Network",
                "Discovery UDP",
                STATUS_OK if is_expected else STATUS_WARNING,
                (
                    "Robot Discovery Server is listening."
                    if is_expected
                    else "UDP port is occupied by an unexpected process."
                ),
                f"UDP port: {discovery_port}; PID: {pid}; Process: {name}; Command: {command}",
            )

    # --------------------------------------------------------
    # SSH
    # --------------------------------------------------------

    def check_ssh(self):
        ssh_path = shutil.which("ssh")

        self.add(
            "SSH",
            "OpenSSH Client",
            STATUS_OK if ssh_path else STATUS_MISSING,
            ssh_path or "ssh.exe was not found.",
        )

        self.add(
            "SSH",
            "Private Key",
            STATUS_OK if SSH_KEY.is_file() else STATUS_MISSING,
            "SSH key found." if SSH_KEY.is_file() else "SSH private key is missing.",
            str(SSH_KEY),
        )

    # --------------------------------------------------------
    # Main
    # --------------------------------------------------------

    def run_all(self):
        self.results.clear()

        self.check_windows()
        self.check_python()
        self.check_tkinter()
        self.check_backend()
        self.check_frontend()
        self.check_mediamtx()
        self.check_discovery_config()
        self.check_application_config()
        self.check_tcp_ports()
        self.check_udp_discovery()
        self.check_ssh()

        return self.results

    def print_report(self):
        results = self.run_all()

        print("\n" + "=" * 65)
        print("ROBOT SERVER MANAGER - REQUIREMENTS REPORT")
        print("=" * 65)

        for item in results:
            print(f"\n[{item.status}] {item.category} - {item.name}")
            print(f"  {item.message}")

            if item.details:
                print(f"  {item.details}")

        counts = {
            status: sum(1 for item in results if item.status == status)
            for status in [
                STATUS_OK,
                STATUS_MISSING,
                STATUS_INCOMPATIBLE,
                STATUS_WARNING,
            ]
        }

        print("\n" + "=" * 65)
        print("SUMMARY")
        print("=" * 65)

        for status, count in counts.items():
            print(f"{status}: {count}")

        print(f"TOTAL: {len(results)}")

        return results


if __name__ == "__main__":
    checker = RequirementsChecker()
    checker.print_report()
