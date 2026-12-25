
import subprocess
import winreg

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


# Múi giờ hệ thống Robot
LOCAL_TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")


def get_server_time():
    """
    Lấy thời gian hiện tại từ đồng hồ hệ thống Windows.
    Thời gian chuẩn nội bộ được sử dụng theo UTC.
    """

    utc_now = datetime.now(timezone.utc)
    local_now = utc_now.astimezone(LOCAL_TIMEZONE)

    return {
        "timezone": "Asia/Ho_Chi_Minh",
        "utc": utc_now.isoformat(),
        "local": local_now.isoformat(),
        "unix_timestamp": utc_now.timestamp()
    }


def get_windows_time_status():
    """
    Đọc trạng thái đồng bộ Windows Time.
    Nguồn NTP được lấy từ Windows Registry.
    """

    try:
        status_result = subprocess.run(
            ["w32tm", "/query", "/status"],
            capture_output=True,
            text=True,
            timeout=5
        )

        if status_result.returncode != 0:
            return {
                "service": "unknown",
                "synchronized": False,
                "error": (
                    status_result.stderr.strip()
                    or status_result.stdout.strip()
                    or "Unable to read Windows Time status"
                )
            }

        status_data = {}

        for line in status_result.stdout.splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                status_data[key.strip()] = value.strip()

        leap_indicator = status_data.get("Leap Indicator", "")
        stratum_text = status_data.get("Stratum", "0")

        try:
            stratum = int(stratum_text.split()[0])
        except (ValueError, IndexError):
            stratum = 0

        synchronized = (
            leap_indicator.startswith("0")
            and stratum > 0
        )

        registry_path = (
            r"SYSTEM\CurrentControlSet\Services\W32Time"
            r"\Parameters"
        )

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            registry_path,
            0,
            winreg.KEY_READ
        ) as key:
            ntp_server, _ = winreg.QueryValueEx(
                key,
                "NtpServer"
            )

        ntp_servers = [
            server.split(",")[0]
            for server in ntp_server.split()
        ]

        return {
            "service": "running",
            "synchronized": synchronized,
            "ntp_servers": ntp_servers,
            "leap_indicator": leap_indicator,
            "stratum": stratum,
            "last_successful_sync": status_data.get(
                "Last Successful Sync Time",
                "unknown"
            )
        }

    except subprocess.TimeoutExpired:
        return {
            "service": "unknown",
            "synchronized": False,
            "error": "Windows Time query timed out"
        }

    except Exception as error:
        return {
            "service": "unknown",
            "synchronized": False,
            "error": str(error)
        }
