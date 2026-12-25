(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

  const clock = $("#clock");
  const date = $("#date");
  const videoClock = $("#videoClock");
  const eventLog = $("#eventLog");
  const lastCommand = $("#lastCommand");
  const speedSlider = $("#speedSlider");
  const speedValue = $("#speedValue");
  const joystick = $("#joystick");
  const joyKnob = $("#joyKnob");
  const cameraFrame = $("#cameraFrame");

  // ==============================
  // MONITOR DOM ELEMENTS
  // ==============================

  const piStatusPill = $("#piStatusPill");
  const monitorModeTag = $("#monitorModeTag");

  const piSystemState = $("#piSystemState");
  const backendSystemState = $("#backendSystemState");
  const backendConnectionStatus = $("#backendConnectionStatus");

  const cpuUsageValue = $("#cpuUsageValue");
  const cpuTempValue = $("#cpuTempValue");
  const ramUsageValue = $("#ramUsageValue");
  const diskUsageValue = $("#diskUsageValue");

  const piIpAddress = $("#piIpAddress");
  const backendLatency = $("#backendLatency");
  const piUptime = $("#piUptime");
  const cpuLoadAverage = $("#cpuLoadAverage");
  const networkSpeed = $("#networkSpeed");

  const syncTimeBtn = $("#syncTimeBtn");
  const syncTimeText = $("#syncTimeText");

  // ==============================
  // SERVER CONNECTION CONFIGURATION
  // ==============================

  // Tự xác định IP máy chủ từ địa chỉ đang mở Dashboard
  const SERVER_HOST = window.location.hostname;

  const BACKEND_URL = `http://${SERVER_HOST}:8001`;
  const STREAM_URL = `http://${SERVER_HOST}:8889/camera`;

  // Gán địa chỉ camera theo máy chủ đang phục vụ Dashboard
  if (cameraFrame) {
    cameraFrame.src = STREAM_URL;
  }

  // ==============================
  // MONITOR CONFIGURATION
  // ==============================

  const MONITOR_URL = `${BACKEND_URL}/api/monitor/`;
  const MONITOR_INTERVAL = 2000;

  let monitorTimer = null;
  let monitorLastUpdate = null;
  let serverTimeBase = null;
  let serverTimeAnchor = null;

  let activeCommand = "NONE";
  let pointerActive = false;

  // ==============================
  // MONITOR FORMAT HELPERS
  // ==============================

  // Chuyển đổi byte/s thành KB/s hoặc MB/s
  function formatNetworkRate(bytesPerSecond) {
    if (!Number.isFinite(bytesPerSecond)) {
      return "--";
    }
    if (bytesPerSecond >= 1024 * 1024) {
      return `${(bytesPerSecond / (1024 * 1024)).toFixed(2)} MB/s`;
    }
    return `${(bytesPerSecond / 1024).toFixed(2)} KB/s`;
  }


  // Chuyển uptime thành ngày, giờ, phút
  function formatUptime(seconds) {
    if (!Number.isFinite(seconds) || seconds < 0) {
      return "--";
    }

    const totalSeconds = Math.floor(seconds);
    const days = Math.floor(totalSeconds / 86400);
    const hours = Math.floor((totalSeconds % 86400) / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);

    if (days > 0) {
      return `${days}d ${hours}h ${minutes}m`;
    }

    if (hours > 0) {
      return `${hours}h ${minutes}m`;
    }

    return `${minutes}m`;
  }

  // ==============================
  // FETCH MONITOR DATA
  // ==============================

  async function fetchMonitorData() {
    try {
      const response = await fetch(MONITOR_URL, {
        method: "GET",
        cache: "no-store"
      });

      if (!response.ok) {
        throw new Error(
          `Monitor API HTTP ${response.status}`
        );
      }

      const result = await response.json();

      if (!result.success || !result.data) {
        throw new Error(
          "Backend chưa có dữ liệu Monitor."
        );
      }

      updateMonitorTelemetry(result.data);

      monitorLastUpdate = Date.now();

      return true;

    } catch (error) {
      console.error(
        "Lỗi lấy dữ liệu Monitor:",
        error
      );

      return false;
    }
  }

  function updateMonitorStatus(isPiOnline, isBackendOnline) {

    // Trạng thái Raspberry Pi trên nhãn ROVER
    if (piStatusPill) {
      piStatusPill.classList.toggle(
        "status-idle",
        !isPiOnline
      );

      piStatusPill.classList.toggle(
        "status-online",
        isPiOnline
      );

      piStatusPill.innerHTML =
        `<i></i>${isPiOnline ? " Sẵn sàng" : " Ngoại tuyến"}`;
    }

    // Trạng thái Raspberry Pi trong SYSTEM STATUS
    if (piSystemState) {
      piSystemState.textContent =
        isPiOnline ? "ONLINE" : "OFFLINE";

      piSystemState.classList.toggle("pending", !isPiOnline);
      piSystemState.classList.toggle("connected", isPiOnline);
    }

    // Trạng thái Backend API
    if (backendSystemState) {
      backendSystemState.textContent =
        isBackendOnline ? "ONLINE" : "OFFLINE";
      backendSystemState.classList.toggle("pending", !isBackendOnline);
      backendSystemState.classList.toggle("connected", isBackendOnline);
    }

    // Trạng thái kết nối Backend
    if (backendConnectionStatus) {
      backendConnectionStatus.textContent =
        isBackendOnline ? "CONNECTED" : "OFFLINE";
      backendConnectionStatus.classList.toggle("pending", !isBackendOnline);
      backendConnectionStatus.classList.toggle("connected", isBackendOnline);      
    }

    // Trạng thái Monitor
    if (monitorModeTag) {
      monitorModeTag.textContent =
        isPiOnline ? "trực tiếp" : "không tín hiệu";
    }
  }

  // ==============================
  // CHECK MONITOR DATA FRESHNESS
  // ==============================

  function isMonitorDataFresh(receivedAt) {
    if (!receivedAt) {
      return false;
    }

    const receivedTime = new Date(receivedAt).getTime();

    if (!Number.isFinite(receivedTime)) {
      return false;
    }

    const serverNow = getServerNow();

    if (!serverNow) {
      return false;
    }

    const age = serverNow.getTime() - receivedTime;

    // Dữ liệu được xem là hợp lệ nếu không quá 6 giây
    return age >= 0 && age <= 6000;
  }

  // ==============================
  // CHECK MONITOR CONNECTION
  // ==============================

  async function checkMonitorConnection() {
    try {
      const response = await fetch(
        `${BACKEND_URL}/api/monitor/status`,
        {
          method: "GET",
          cache: "no-store"
        }
      );

      if (!response.ok) {
        throw new Error(
          `Monitor Status HTTP ${response.status}`
        );
      }

      const status = await response.json();

      const isBackendOnline = true;

      const isPiOnline =
        status.data_available === true &&
        isMonitorDataFresh(status.last_received_at);

      updateMonitorStatus(
        isPiOnline,
        isBackendOnline
      );

      return {
        backendOnline: isBackendOnline,
        piOnline: isPiOnline
      };

    } catch (error) {
      console.error(
        "Lỗi kiểm tra trạng thái Monitor:",
        error
      );

      updateMonitorStatus(false, false);

      return {
        backendOnline: false,
        piOnline: false
      };
    }
  }

  // ==============================
  // CLEAR MONITOR TELEMETRY
  // ==============================

  function clearMonitorTelemetry() {

    // CPU
    if (cpuUsageValue) {
      cpuUsageValue.innerHTML = `-- <em>%</em>`;
    }

    if (cpuTempValue) {
      cpuTempValue.innerHTML = `-- <em>°C</em>`;
    }

    // RAM và Disk
    if (ramUsageValue) {
      ramUsageValue.innerHTML = `-- <em>%</em>`;
    }

    if (diskUsageValue) {
      diskUsageValue.innerHTML = `-- <em>%</em>`;
    }

    // Network và System
    if (piIpAddress) {
      piIpAddress.textContent = "--";
    }

    if (backendLatency) {
      backendLatency.textContent = "-- ms";
    }

    if (piUptime) {
      piUptime.textContent = "--";
    }

    if (cpuLoadAverage) {
      cpuLoadAverage.textContent = "--";
    }

    if (networkSpeed) {
      networkSpeed.textContent = "-- / --";
    }

    // Xóa thời điểm cập nhật gần nhất
    monitorLastUpdate = null;
  }

  // ==============================
  // MONITOR UPDATE LOOP
  // ==============================

  async function updateMonitor() {
    const connection = await checkMonitorConnection();

    if (!connection.piOnline) {
      clearMonitorTelemetry();
      return;
    }

    const success = await fetchMonitorData();

    if (!success) {
      clearMonitorTelemetry();
      updateMonitorStatus(false, connection.backendOnline);
    }
  }


  // Khởi động chu kỳ cập nhật Monitor
  function startMonitor() {
    if (monitorTimer !== null) {
      return;
    }

    updateMonitor();

    monitorTimer = setInterval(
      updateMonitor,
      MONITOR_INTERVAL
    );
  }
  
  // ==============================
  // UPDATE MONITOR TELEMETRY
  // ==============================

  function updateMonitorTelemetry(data) {
    const system = data?.system;
    const network = data?.network;

    if (!system || !network) {
      return;
    }

    const cpu = system.cpu || {};
    const memory = system.memory || {};
    const disk = system.disk || {};
    const runtime = system.system || {};
    const load = runtime.load_average || {};
    const backend = network.backend || {};
    const traffic = network.traffic || {};

    // CPU Usage
    if (cpuUsageValue) {
      cpuUsageValue.innerHTML =
        `${Number(cpu.usage_percent).toFixed(1)} <em>%</em>`;
    }

    // CPU Temperature
    if (cpuTempValue) {
      const temperature = cpu.temperature_c;

      cpuTempValue.innerHTML =
        temperature == null
          ? `-- <em>°C</em>`
          : `${Number(temperature).toFixed(1)} <em>°C</em>`;
    }

    // RAM Usage
    if (ramUsageValue) {
      ramUsageValue.innerHTML =
        `${Number(memory.usage_percent).toFixed(1)} <em>%</em>`;
    }

    // Disk Usage
    if (diskUsageValue) {
      diskUsageValue.innerHTML =
        `${Number(disk.usage_percent).toFixed(1)} <em>%</em>`;
    }

    // IP Address
    if (piIpAddress) {
      piIpAddress.textContent = network.ip_address || "--";
    }

    // Backend Latency
    if (backendLatency) {
      backendLatency.textContent =
        backend.latency_ms == null
          ? "-- ms"
          : `${Number(backend.latency_ms).toFixed(1)} ms`;
    }

    // Uptime
    if (piUptime) {
      piUptime.textContent =
        formatUptime(runtime.uptime_seconds);
    }

    // CPU Load Average
    if (cpuLoadAverage) {
      const values = [
        load["1min"],
        load["5min"],
        load["15min"]
      ];

      cpuLoadAverage.textContent =
        values.every(Number.isFinite)
          ? values.map(value => Number(value).toFixed(2)).join(" / ")
          : "--";
    }

    // Network Download / Upload
    if (networkSpeed) {
      const download = formatNetworkRate(
        traffic.download_bytes_per_sec
      );

      const upload = formatNetworkRate(
        traffic.upload_bytes_per_sec
      );

      networkSpeed.textContent =
        `${download} / ${upload}`;
    }
  }

  function getServerNow() {
  if (serverTimeBase === null || serverTimeAnchor === null) {
    return null;
  }

  return new Date(
    serverTimeBase + performance.now() - serverTimeAnchor
  );
}


function updateClock() {
  const now = getServerNow();

  if (!now) {
    if (clock) clock.textContent = "--:--:--";
    if (videoClock) videoClock.textContent = "--:--:--";
    if (date) date.textContent = "WAITING FOR BACKEND";
    return;
  }

  const options = {
    timeZone: "Asia/Ho_Chi_Minh",
    hour12: false
  };

  const time = now.toLocaleTimeString("vi-VN", options);

  const day = now.toLocaleDateString("vi-VN", {
    ...options,
    weekday: "short",
    day: "2-digit",
    month: "short",
    year: "numeric"
  });
  if (clock) clock.textContent = time;
  if (videoClock) videoClock.textContent = time;
  if (date) date.textContent = day.toUpperCase();
}

  function addLog(message, type = "info") {
    if (!eventLog) return;
    const row = document.createElement("div");
    row.className = "event-row";
    const time = document.createElement("time");
    
    const now = getServerNow();
    time.textContent = now
      ? now.toLocaleTimeString("vi-VN", {
          timeZone: "Asia/Ho_Chi_Minh",
          hour12: false
        })
      : "--:--:--";
    const mark = document.createElement("span");
    mark.className = `event-mark ${type}`;
    const text = document.createElement("p");
    text.textContent = message;
    row.append(time, mark, text);
    eventLog.prepend(row);
    while (eventLog.children.length > 8) eventLog.lastElementChild.remove();
  }

// ==========================================
// ĐỒNG BỘ ĐỒNG HỒ VỚI WINDOWS BACKEND
// ==========================================
async function syncBackendClock() {
  try {
    const response = await fetch(
      `${BACKEND_URL}/api/time/`,
      { cache: "no-store" }
    );
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    const data = await response.json();
    const timestamp = Number(data.unix_timestamp);
    if (!Number.isFinite(timestamp)) {
      throw new Error("Backend trả về timestamp không hợp lệ.");
    }
    serverTimeBase = timestamp * 1000;
    serverTimeAnchor = performance.now();
    updateClock();
    return true;
  } catch (error) {
    console.error("Backend time error:", error);
    return false;
  }
}
// Tự động cập nhật đồng hồ từ Backend mỗi 10 giây
window.setInterval(syncBackendClock, 10000);
  // This prototype updates only the local interface. It does not transmit commands.
  function setCommand(command) {
    activeCommand = command.toUpperCase();
    if (lastCommand) lastCommand.textContent = activeCommand;
    $$(".direction-btn").forEach(button => {
      button.classList.toggle("active", button.dataset.command === command);
    });
    addLog(`Local control input: ${activeCommand}`, command === "stop" ? "warning" : "info");
  }
  function resetJoystick() {
    if (!joyKnob) return;
    joyKnob.style.left = "50%";
    joyKnob.style.top = "50%";
  }
  function moveJoystick(event) {
    if (!joystick || !joyKnob) return;
    const rect = joystick.getBoundingClientRect();
    const centerX = rect.width / 2;
    const centerY = rect.height / 2;
    const maxRadius = rect.width * 0.31;
    let dx = event.clientX - rect.left - centerX;
    let dy = event.clientY - rect.top - centerY;
    const distance = Math.hypot(dx, dy);
    if (distance > maxRadius) {
      dx = dx / distance * maxRadius;
      dy = dy / distance * maxRadius;
    }
    joyKnob.style.left = `${centerX + dx}px`;
    joyKnob.style.top = `${centerY + dy}px`;
    const threshold = 18;
    if (Math.abs(dx) < threshold && Math.abs(dy) < threshold) setCommand("stop");
    else if (Math.abs(dx) > Math.abs(dy)) setCommand(dx > 0 ? "right" : "left");
    else setCommand(dy > 0 ? "reverse" : "forward");
  }
  $$(".direction-btn").forEach(button => {
    button.addEventListener("click", () => {
      const command = button.dataset.command;
      setCommand(command);
      if (command === "stop") resetJoystick();
    });
  });
  if (joystick) {
    joystick.addEventListener("pointerdown", event => {
      pointerActive = true;
      joystick.setPointerCapture(event.pointerId);
      moveJoystick(event);
    });
    joystick.addEventListener("pointermove", event => {
      if (pointerActive) moveJoystick(event);
    });
    const release = () => {
      if (!pointerActive) return;
      pointerActive = false;
      resetJoystick();
      setCommand("stop");
    };
    joystick.addEventListener("pointerup", release);
    joystick.addEventListener("pointercancel", release);
    joystick.addEventListener("lostpointercapture", release);
  }
  const keyMap = {
    ArrowUp: "forward", w: "forward", W: "forward",
    ArrowDown: "reverse", s: "reverse", S: "reverse",
    ArrowLeft: "left", a: "left", A: "left",
    ArrowRight: "right", d: "right", D: "right",
    " ": "stop"
  };
  document.addEventListener("keydown", event => {
    if (event.repeat || event.target.matches("input, textarea, select")) return;
    const command = keyMap[event.key];
    if (!command) return;
    event.preventDefault();
    setCommand(command);
  });
  document.addEventListener("keyup", event => {
    if (keyMap[event.key] && event.key !== " ") {
      setCommand("stop");
      resetJoystick();
    }
  });
  window.addEventListener("blur", () => {
    setCommand("stop");
    resetJoystick();
  });
  if (speedSlider && speedValue) {
    speedSlider.addEventListener("input", () => {
      speedValue.textContent = `${speedSlider.value}%`;
    });
  }
  function reloadStream() {
    if (!cameraFrame) return;
    cameraFrame.src = "about:blank";
    window.setTimeout(() => { cameraFrame.src = STREAM_URL; }, 120);
    addLog("Requested camera player reload", "info");
  }

// ==========================================
// ĐỒNG BỘ THỜI GIAN RASPBERRY PI
// ==========================================
if (syncTimeBtn) {
  syncTimeBtn.addEventListener("click", async () => {
    if (syncTimeBtn.disabled) return;
    syncTimeBtn.disabled = true;
    syncTimeBtn.classList.add("syncing");
    if (syncTimeText) {
      syncTimeText.textContent = "Đang đồng bộ...";
    }
    addLog("Đang yêu cầu Raspberry Pi đồng bộ thời gian...", "info");
    try {
      const response = await fetch(
        `${BACKEND_URL}/api/time/sync`,
        { method: "POST" }
      );
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.detail || `HTTP ${response.status}`);
      }
      await syncBackendClock();
      addLog(data.message, "success");
    } catch (error) {
      console.error("Pi time sync error:", error);
      addLog(
        `Đồng bộ thời gian thất bại: ${error.message}`,
        "warning"
      );
    } finally {
      syncTimeBtn.disabled = false;
      syncTimeBtn.classList.remove("syncing");

      if (syncTimeText) {
        syncTimeText.textContent = "Đồng bộ thời gian";
      }
    }
  });
}
  $("#reloadVideo")?.addEventListener("click", reloadStream);
  $("#cameraToggle")?.addEventListener("click", reloadStream);
  $("#clearLog")?.addEventListener("click", () => {
    if (eventLog) eventLog.replaceChildren();
    addLog("Local event log cleared", "success");
  });
  $("#fullscreenBtn")?.addEventListener("click", async () => {
    try {
      if (!document.fullscreenElement) await document.documentElement.requestFullscreen();
      else await document.exitFullscreen();
    } catch (error) {
      addLog("Chế độ toàn màn hình không được hỗ trợ trên thiết bị này", "warning");
    }
  });
  
  updateClock();
  window.setInterval(updateClock, 1000);
  syncBackendClock();
  startMonitor();
  addLog("Giao diện khởi tạo thành công", "success");

// ==========================================
// CHỨC NĂNG CHUYỂN ĐỔI GIAO DIỆN SÁNG / TỐI
// ==========================================
const themeToggle = $("#themeToggle");          // Lấy nút chuyển đổi giao diện
const htmlElement = document.documentElement;   // Lấy phần tử HTML gốc của trang

// Hàm cập nhật chế độ giao diện
function updateTheme(theme) {
    htmlElement.setAttribute("data-theme", theme);        // Thiết lập thuộc tính data-theme cho HTML
    // Cập nhật nội dung hiển thị trên nút
    if (theme === "dark") {
        themeToggle.textContent = "Chuyển giao diện sáng";
    } else {
        themeToggle.textContent = "Chuyển giao diện tối";
    }
}
// Xử lý khi nhấn nút chuyển đổi
if (themeToggle) {
    themeToggle.addEventListener("click", function () {      
        const currentTheme = htmlElement.getAttribute("data-theme");  // Kiểm tra chế độ giao diện hiện tại       
        const newTheme = currentTheme === "light" ? "dark" : "light"; // Chuyển sang chế độ đối lập
        updateTheme(newTheme);                                        // Cập nhật giao diện
    });
}
})();