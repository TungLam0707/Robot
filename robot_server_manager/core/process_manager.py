
import ast
import logging
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


# ============================================================
# ROBOT SERVER MANAGER - PROCESS MANAGER
# Version: 0.1.0
# Manual process control
# ============================================================

ROBOT_ROOT = Path(r"D:\robot")

BACKEND_DIR = ROBOT_ROOT / "robot_web_dashboard_backend"
FRONTEND_DIR = ROBOT_ROOT / "robot_web_dashboard_frontend"
MEDIAMTX_DIR = ROBOT_ROOT / "mediamtx"

DISCOVERY_CONFIG = BACKEND_DIR / "discovery" / "discovery_config.py"

BACKEND_PYTHON = (
    BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
)

FRONTEND_PYTHON = (
    Path.home()
    / "AppData" / "Local" / "Programs"
    / "Python" / "Python314" / "python.exe"
)

MEDIAMTX_EXE = MEDIAMTX_DIR / "mediamtx.exe"

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOG_DIR / "process_manager.log"


# ============================================================
# LOGGING
# ============================================================

LOG_DIR.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    encoding="utf-8",
)

logger = logging.getLogger("RobotProcessManager")


# ============================================================
# SERVICE CONFIGURATION
# ============================================================

@dataclass
class ServiceConfig:
    name: str
    command: list[str]
    working_dir: Path
    description: str
    process_hint: str
    port: Optional[int] = None


def read_discovery_services(discovery_config=DISCOVERY_CONFIG):
    if not discovery_config.is_file():
        raise FileNotFoundError(
            f"Discovery config not found: {discovery_config}"
        )

    source = discovery_config.read_text(encoding="utf-8")
    tree = ast.parse(source)

    services = None

    for node in tree.body:
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue

        targets = (
            node.targets
            if isinstance(node, ast.Assign)
            else [node.target]
        )

        for target in targets:
            if isinstance(target, ast.Name):
                if target.id == "SERVER_SERVICES":
                    services = ast.literal_eval(node.value)

    if not isinstance(services, dict):
        raise ValueError(
            "Cannot read SERVER_SERVICES from Discovery config."
        )

    required = {"api", "dashboard", "rtsp", "hls", "webrtc"}

    missing = required - services.keys()

    if missing:
        raise ValueError(
            f"Missing Discovery services: {sorted(missing)}"
        )

    return services


# ============================================================
# PROCESS MANAGER
# ============================================================

class ProcessManager:

    def __init__(self, robot_root=None):
        self.processes = {}
        self.robot_root = Path(robot_root or ROBOT_ROOT).expanduser()
        self.backend_dir = self.robot_root / "robot_web_dashboard_backend"
        self.frontend_dir = self.robot_root / "robot_web_dashboard_frontend"
        self.mediamtx_dir = self.robot_root / "mediamtx"
        self.discovery_config = self.backend_dir / "discovery" / "discovery_config.py"
        self.backend_python = self.backend_dir / ".venv" / "Scripts" / "python.exe"
        # Frontend là web tĩnh, có thể chạy bằng Python trong Backend .venv.
        self.frontend_python = self.backend_python
        self.mediamtx_exe = self.mediamtx_dir / "mediamtx.exe"
        self.services = read_discovery_services(self.discovery_config)

        self.configs = {
            "discovery": ServiceConfig(
                name="Discovery Server",
                command=[
                    str(self.backend_python),
                    "-m",
                    "discovery.discovery_server",
                ],
                working_dir=self.backend_dir,
                description="Robot device discovery service",
                process_hint="discovery.discovery_server",
            ),

            "backend": ServiceConfig(
                name="Backend",
                command=[
                    str(self.backend_python),
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    str(self.services["api"]),
                ],
                working_dir=self.backend_dir,
                description="FastAPI backend service",
                process_hint="uvicorn",
                port=self.services["api"],
            ),

            "frontend": ServiceConfig(
                name="Frontend",
                command=[
                    str(self.frontend_python),
                    "-m",
                    "http.server",
                    str(self.services["dashboard"]),
                    "--bind",
                    "0.0.0.0",
                ],
                working_dir=self.frontend_dir,
                description="Robot web dashboard",
                process_hint="http.server",
                port=self.services["dashboard"],
            ),

            "mediamtx": ServiceConfig(
                name="MediaMTX",
                command=[str(self.mediamtx_exe)],
                working_dir=self.mediamtx_dir,
                description="Robot video streaming server",
                process_hint="mediamtx.exe",
            ),
        }

        logger.info("Process Manager initialized.")




    def get_running_processes(self):
        """
        Read Windows processes through CIM.
        This method does not start or stop processes.
        """
        powershell_script = (
            "Get-CimInstance Win32_Process | "
            "Select-Object ProcessId,ParentProcessId,"
            "Name,ExecutablePath,CommandLine | "
            "ConvertTo-Json -Compress"
        )

        try:
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    powershell_script,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            if not result.stdout.strip():
                return [], None

            data = __import__("json").loads(result.stdout)

            if isinstance(data, dict):
                data = [data]

            return data, None

        except Exception as exc:
            logger.error("Cannot inspect Windows processes: %s", exc)
            return None, str(exc)


    def find_service_processes(self, service_key, processes=None):
        """
        Identify processes belonging to a Robot service.
        Uses executable path and command line, not fixed PIDs.
        """
        if service_key not in self.configs:
            return []

        if processes is None:
            processes, error = self.get_running_processes()

            if processes is None:
                raise RuntimeError(error)

        config = self.configs[service_key]

        expected_dir = str(config.working_dir).lower()
        expected_hint = config.process_hint.lower()
        matches = []

        for proc in processes:
            executable = (proc.get("ExecutablePath") or "").lower()
            command = (proc.get("CommandLine") or "").lower()

            if service_key == "mediamtx":
                is_match = (
                    Path(executable).name.lower() == "mediamtx.exe"
                    and executable.startswith(expected_dir)
                )

            elif service_key == "frontend":
                is_match = (
                    "http.server" in command
                    and str(self.services["dashboard"]) in command
                    and Path(executable).resolve() == Path(self.frontend_python).resolve()
                )

            else:
                is_match = (
                    expected_hint in command
                    and expected_dir in command
                )

            if is_match:
                matches.append(proc)

        return matches



    def get_service_status(self, service_key):
        """
        Return the current state of a Robot service.
        This method does not start or stop processes.
        """
        if service_key not in self.configs:
            return {
                "service": service_key,
                "status": "UNKNOWN",
                "pids": [],
                "error": "Unknown service",
            }

        try:
            processes, error = self.get_running_processes()

            if processes is None:
                return {
                    "service": self.configs[service_key].name,
                    "status": "UNKNOWN",
                    "pids": [],
                    "error": error,
                }

            matches = self.find_service_processes(
                service_key,
                processes,
            )

            matched_pids = {
                int(proc["ProcessId"])
                for proc in matches
                if proc.get("ProcessId") is not None
            }

            pids = sorted(
                int(proc["ProcessId"])
                for proc in matches
                if int(proc.get("ParentProcessId") or 0)
                not in matched_pids
            )

            return {
                "service": self.configs[service_key].name,
                "status": "RUNNING" if pids else "STOPPED",
                "pids": pids,
                "error": None,
            }

        except Exception as exc:
            logger.error(
                "Cannot get status for %s: %s",
                service_key,
                exc,
            )

            return {
                "service": self.configs[service_key].name,
                "status": "UNKNOWN",
                "pids": [],
                "error": str(exc),
            }


    def get_all_status(self):
        """Kiểm tra tất cả dịch vụ bằng một lần truy vấn tiến trình Windows."""
        processes, error = self.get_running_processes()
        if processes is None:
            return {
                key: {
                    "service": config.name,
                    "status": "UNKNOWN",
                    "pids": [],
                    "error": error,
                }
                for key, config in self.configs.items()
            }

        results = {}
        for key, config in self.configs.items():
            try:
                matches = self.find_service_processes(key, processes)
                matched_pids = {
                    int(proc["ProcessId"])
                    for proc in matches
                    if proc.get("ProcessId") is not None
                }
                pids = sorted(
                    int(proc["ProcessId"])
                    for proc in matches
                    if int(proc.get("ParentProcessId") or 0) not in matched_pids
                )
                results[key] = {
                    "service": config.name,
                    "status": "RUNNING" if pids else "STOPPED",
                    "pids": pids,
                    "error": None,
                }
            except Exception as exc:
                logger.error("Cannot get status for %s: %s", key, exc)
                results[key] = {
                    "service": config.name,
                    "status": "UNKNOWN",
                    "pids": [],
                    "error": str(exc),
                }
        return results


    def get_service_root_processes(self, service_key):
        """
        Identify root processes of a Robot service.
        Excludes child processes to avoid duplicate termination.
        """
        processes, error = self.get_running_processes()

        if processes is None:
            raise RuntimeError(error)

        matches = self.find_service_processes(
            service_key,
            processes,
        )

        matched_pids = {
            int(proc["ProcessId"])
            for proc in matches
        }

        roots = []

        for proc in matches:
            parent_pid = int(proc.get("ParentProcessId") or 0)

            if parent_pid not in matched_pids:
                roots.append(proc)

        return roots



    def stop_service(self, service_key):
        """
        Stop a Robot service and its verified process tree.
        """
        if service_key not in self.configs:
            return {
                "success": False,
                "status": "UNKNOWN",
                "message": f"Unknown service: {service_key}",
            }

        config = self.configs[service_key]

        try:
            current = self.get_service_status(service_key)

            if current["status"] == "UNKNOWN":
                return {
                    "success": False,
                    "status": "UNKNOWN",
                    "message": current["error"],
                }

            if current["status"] == "STOPPED":
                return {
                    "success": True,
                    "status": "ALREADY_STOPPED",
                    "message": f"{config.name} is already stopped.",
                }

            roots = self.get_service_root_processes(
                service_key
            )

            if not roots:
                return {
                    "success": False,
                    "status": "ERROR",
                    "message": "Cannot identify service root process.",
                }

            stopped_pids = []

            for root in roots:
                pid = int(root["ProcessId"])

                verified = self.find_service_processes(
                    service_key
                )

                verified_pids = {
                    int(proc["ProcessId"])
                    for proc in verified
                }

                if pid not in verified_pids:
                    raise RuntimeError(
                        f"PID {pid} failed ownership verification."
                    )

                result = subprocess.run(
                    [
                        "taskkill.exe",
                        "/PID",
                        str(pid),
                        "/T",
                        "/F",
                    ],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )

                if result.returncode != 0:
                    raise RuntimeError(
                        f"Cannot stop PID {pid}: "
                        f"{result.stderr.strip() or result.stdout.strip()}"
                    )

                stopped_pids.append(pid)

            final_status = self.get_service_status(service_key)

            if final_status["status"] != "STOPPED":
                return {
                    "success": False,
                    "status": "STOP_FAILED",
                    "message": (
                        f"{config.name} is still running: "
                        f"{final_status['pids']}"
                    ),
                }

            logger.info(
                "Stop requested for %s, root PIDs: %s",
                service_key,
                stopped_pids,
            )

            return {
                "success": True,
                "status": "STOPPED",
                "message": f"{config.name} stopped successfully.",
                "pids": stopped_pids,
            }

        except Exception as exc:
            logger.error(
                "Cannot stop %s: %s",
                service_key,
                exc,
            )

            return {
                "success": False,
                "status": "ERROR",
                "message": str(exc),
            }


    def restart_service(self, service_key):
        """
        Restart one Robot service safely.
        """
        if service_key not in self.configs:
            return {
                "success": False,
                "status": "UNKNOWN",
                "message": f"Unknown service: {service_key}",
            }

        config = self.configs[service_key]

        try:
            current = self.get_service_status(service_key)

            if current["status"] == "UNKNOWN":
                return {
                    "success": False,
                    "status": "UNKNOWN",
                    "message": current["error"],
                }

            if current["status"] == "RUNNING":
                stop_result = self.stop_service(service_key)

                if not stop_result["success"]:
                    return stop_result

                if stop_result["status"] != "STOPPED":
                    return {
                        "success": False,
                        "status": "STOP_FAILED",
                        "message": stop_result["message"],
                    }

            start_result = self.start_service(service_key)

            if not start_result["success"]:
                return start_result

            for _ in range(30):
                time.sleep(0.5)
                current = self.get_service_status(service_key)

                if current["status"] == "RUNNING":
                    if config.port:
                        port_check = self.check_service_port(service_key)

                        if port_check["available"] and port_check["expected_owners"]:
                            return {
                                "success": True,
                                "status": "RESTARTED",
                                "message": f"{config.name} restarted and verified.",
                                "pids": current["pids"],
                            }
                    else:
                        return {
                            "success": True,
                            "status": "RESTARTED",
                            "message": f"{config.name} restarted and verified.",
                            "pids": current["pids"],
                        }

            return {
                "success": False,
                "status": "START_TIMEOUT",
                "message": f"{config.name} did not become ready within 15 seconds.",
                "start_result": start_result,
            }

        except Exception as exc:
            logger.error(
                "Cannot restart %s: %s",
                service_key,
                exc,
            )

            return {
                "success": False,
                "status": "ERROR",
                "message": str(exc),
            }



    def is_port_in_use(self, port):
        """
        Check whether a TCP port is already occupied.
        """
        if not port:
            return False

        script = (
            f"Get-NetTCPConnection -State Listen "
            f"-LocalPort {int(port)} -ErrorAction SilentlyContinue | "
            f"Select-Object -First 1 -ExpandProperty OwningProcess"
        )

        try:
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            return bool(result.stdout.strip())

        except Exception as exc:
            logger.error(
                "Cannot check TCP port %s: %s",
                port,
                exc,
            )
            raise RuntimeError(
                f"Cannot inspect TCP port {port}: {exc}"
            ) from exc


    def get_port_owner(self, port):
        """
        Return the PID owning a TCP listening port.
        """
        script = (
            f"Get-NetTCPConnection -State Listen "
            f"-LocalPort {int(port)} -ErrorAction SilentlyContinue "
            "| ForEach-Object { $_.OwningProcess }; exit 0"
        )

        try:
            result = subprocess.run(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    script,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip())

            return sorted({
                int(line.strip())
                for line in result.stdout.splitlines()
                if line.strip().isdigit()
            })

        except Exception as exc:
            logger.error(
                "Cannot identify owner of TCP port %s: %s",
                port,
                exc,
            )
            raise RuntimeError(
                f"Cannot identify owner of TCP port {port}: {exc}"
            ) from exc


    def check_service_port(self, service_key):
        """
        Verify whether a service port is available
        or already occupied by the expected Robot service.
        """
        if service_key not in self.configs:
            raise ValueError(
                f"Unknown service: {service_key}"
            )

        config = self.configs[service_key]

        if not config.port:
            return {
                "available": True,
                "conflict": False,
                "owners": [],
                "expected_owners": [],
                "unexpected_owners": [],
            }

        owners = self.get_port_owner(config.port)

        if not owners:
            return {
                "available": True,
                "conflict": False,
                "owners": [],
                "expected_owners": [],
                "unexpected_owners": [],
            }

        service_processes = self.find_service_processes(
            service_key
        )

        service_pids = {
            int(proc["ProcessId"])
            for proc in service_processes
        }

        all_processes, error = self.get_running_processes()

        if all_processes is None:
            raise RuntimeError(error)

        changed = True

        while changed:
            changed = False

            for proc in all_processes:
                pid = int(proc["ProcessId"])
                parent_pid = int(proc["ParentProcessId"])

                if parent_pid in service_pids and pid not in service_pids:
                    service_pids.add(pid)
                    changed = True

        expected_owners = [
            pid for pid in owners
            if pid in service_pids
        ]

        unexpected_owners = [
            pid for pid in owners
            if pid not in service_pids
        ]

        return {
            "available": not unexpected_owners,
            "conflict": bool(unexpected_owners),
            "owners": owners,
            "expected_owners": expected_owners,
            "unexpected_owners": unexpected_owners,
        }


    def check_mediamtx_ports(self):
        """
        Check MediaMTX streaming ports.
        """
        ports = {
            "rtsp": self.services["rtsp"],
            "hls": self.services["hls"],
            "webrtc": self.services["webrtc"],
        }

        result = {}

        mediamtx_processes = self.find_service_processes(
            "mediamtx"
        )

        mediamtx_pids = {
            int(proc["ProcessId"])
            for proc in mediamtx_processes
        }

        for name, port in ports.items():
            owners = self.get_port_owner(port)

            unexpected = [
                pid for pid in owners
                if pid not in mediamtx_pids
            ]

            result[name] = {
                "port": port,
                "owners": owners,
                "available": not unexpected,
                "conflict": bool(unexpected),
                "unexpected_owners": unexpected,
            }

        return result


    def start_service(self, service_key):
        """
        Start one Robot service safely.
        """
        if service_key not in self.configs:
            return {
                "success": False,
                "status": "UNKNOWN",
                "message": f"Unknown service: {service_key}",
            }

        config = self.configs[service_key]

        try:
            current = self.get_service_status(service_key)

            if current["status"] == "UNKNOWN":
                return {
                    "success": False,
                    "status": "UNKNOWN",
                    "message": current["error"],
                }

            if current["status"] == "RUNNING":
                return {
                    "success": True,
                    "status": "ALREADY_RUNNING",
                    "message": f"{config.name} is already running.",
                    "pids": current["pids"],
                }

            if not config.working_dir.is_dir():
                raise FileNotFoundError(
                    f"Working directory not found: {config.working_dir}"
                )

            if not Path(config.command[0]).is_file():
                raise FileNotFoundError(
                    f"Executable not found: {config.command[0]}"
                )

            if service_key == "mediamtx":
                port_checks = self.check_mediamtx_ports()

                conflicts = {
                    name: data["unexpected_owners"]
                    for name, data in port_checks.items()
                    if data["conflict"]
                }

                occupied = {
                    name: data["owners"]
                    for name, data in port_checks.items()
                    if data["owners"]
                }

            else:
                port_check = self.check_service_port(service_key)
                conflicts = (
                    {"service": port_check["unexpected_owners"]}
                    if port_check["conflict"]
                    else {}
                )
                occupied = (
                    {"service": port_check["owners"]}
                    if port_check["owners"]
                    else {}
                )

            if conflicts:
                return {
                    "success": False,
                    "status": "PORT_CONFLICT",
                    "message": f"Port conflict: {conflicts}",
                }

            if occupied:
                return {
                    "success": False,
                    "status": "PORT_OCCUPIED",
                    "message": (
                        f"Ports are occupied but the service "
                        f"was not recognized: {occupied}"
                    ),
                }

            LOG_DIR.mkdir(parents=True, exist_ok=True)

            with open(
                LOG_DIR / f"{service_key}.log",
                "a",
                encoding="utf-8",
            ) as log_file:

                process = subprocess.Popen(
                    config.command,
                    cwd=str(config.working_dir),
                    stdin=subprocess.DEVNULL,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
                )

            self.processes[service_key] = process

            logger.info(
                "Started %s with PID %s",
                service_key,
                process.pid,
            )

            return {
                "success": True,
                "status": "STARTING",
                "message": f"{config.name} is starting.",
                "pid": process.pid,
            }

        except Exception as exc:
            logger.error(
                "Cannot start %s: %s",
                service_key,
                exc,
            )

            return {
                "success": False,
                "status": "ERROR",
                "message": str(exc),
            }


    def start_all(self):
        order = [
            "discovery",
            "mediamtx",
            "backend",
            "frontend",
        ]

        results = {}

        for service_key in order:
            result = self.start_service(service_key)
            results[service_key] = result

            if not result["success"]:
                return {
                    "success": False,
                    "status": "START_FAILED",
                    "failed_service": service_key,
                    "results": results,
                }

            config = self.configs[service_key]
            ready = False

            for _ in range(30):
                time.sleep(0.5)
                current = self.get_service_status(service_key)

                if current["status"] != "RUNNING":
                    continue

                if config.port:
                    port_check = self.check_service_port(service_key)

                    if (
                        port_check["available"]
                        and port_check["expected_owners"]
                    ):
                        ready = True
                        break
                else:
                    ready = True
                    break

            if not ready:
                return {
                    "success": False,
                    "status": "START_TIMEOUT",
                    "failed_service": service_key,
                    "results": results,
                }

        return {
            "success": True,
            "status": "STARTED",
            "message": "All Robot services started and verified.",
            "results": results,
        }

    def stop_all(self):
        order = [
            "frontend",
            "backend",
            "mediamtx",
            "discovery",
        ]

        results = {}
        success = True

        for service_key in order:
            result = self.stop_service(service_key)
            results[service_key] = result

            if not result["success"]:
                success = False
                continue

            verified = False

            for _ in range(20):
                time.sleep(0.5)
                current = self.get_service_status(service_key)

                if current["status"] == "STOPPED":
                    verified = True
                    break

                if current["status"] == "UNKNOWN":
                    break

            if not verified:
                success = False
                results[service_key]["status"] = "STOP_VERIFY_FAILED"
                results[service_key]["message"] = (
                    f"{self.configs[service_key].name} "
                    "could not be confirmed stopped."
                )

        return {
            "success": success,
            "status": "STOPPED" if success else "STOP_INCOMPLETE",
            "results": results,
        }

    def restart_all(self):
        stop_result = self.stop_all()

        if not stop_result["success"]:
            return {
                "success": False,
                "status": "STOP_FAILED",
                "message": "Cannot restart because some services failed to stop.",
                "stop_result": stop_result,
            }

        start_result = self.start_all()

        if not start_result["success"]:
            return {
                "success": False,
                "status": "START_FAILED",
                "message": "Some services failed to restart.",
                "stop_result": stop_result,
                "start_result": start_result,
            }

        return {
            "success": True,
            "status": "RESTARTED",
            "message": "All Robot services restarted and verified.",
            "stop_result": stop_result,
            "start_result": start_result,
        }
