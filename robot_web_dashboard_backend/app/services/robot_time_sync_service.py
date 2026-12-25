import subprocess
from pathlib import Path
from discovery.device_registry import device_registry


# Cấu hình nhận diện Raspberry Pi qua Discovery
PI_DEVICE_ID = "robot-pi2"
PI_USER = "robot"

# SSH private key trên Windows
SSH_KEY = Path.home() / ".ssh" / "robot_backend_ed25519"

# Lệnh cố định được phép thực thi trên Raspberry Pi
REMOTE_COMMAND = (
    "sudo /usr/bin/systemctl start robot-time-sync.service"
)


def trigger_robot_time_sync():
    """
    Yêu cầu Raspberry Pi đồng bộ thời gian từ Windows Backend.
    """

    # Lấy Raspberry Pi từ Discovery Registry
    robot = device_registry.get_device(PI_DEVICE_ID)

    if robot is None or robot.get("status") != "ONLINE":
        raise RuntimeError(
            "Không tìm thấy Raspberry Pi qua Discovery hoặc thiết bị đang OFFLINE."
        )

    pi_host = robot.get("ip_address")

    if not pi_host:
        raise RuntimeError(
            "Discovery chưa cung cấp địa chỉ IP của Raspberry Pi."
        )

    if not SSH_KEY.is_file():
        raise RuntimeError(
            f"Không tìm thấy SSH key: {SSH_KEY}"
        )

    command = [
        "ssh",
        "-i", str(SSH_KEY),
        "-o", "BatchMode=yes",
        "-o", "IdentitiesOnly=yes",
        "-o", "ConnectTimeout=5",
        f"{PI_USER}@{pi_host}",
        REMOTE_COMMAND
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=20,
            check=False
        )

    except FileNotFoundError:
        raise RuntimeError(
            "Không tìm thấy chương trình SSH trên Windows."
        )

    except subprocess.TimeoutExpired:
        raise RuntimeError(
            "Hết thời gian chờ Raspberry Pi đồng bộ."
        )

    if result.returncode != 0:
        error_message = result.stderr.strip()

        raise RuntimeError(
            error_message or "Không thể đồng bộ thời gian Raspberry Pi."
        )

    return {
        "success": True,
        "message": "Raspberry Pi đã đồng bộ thời gian thành công."
    }