// OS Manager sidebar panel – plain web component, no build step.
const DOMAIN = "os_manager";

const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[char]);

const isNumericState = (value) =>
  value !== null && value !== undefined && value !== "" && !["unknown", "unavailable"].includes(value) && Number.isFinite(Number(value));

const fmtNumber = (value, digits = 1) => {
  const num = Number(value);
  return Number.isFinite(num) ? num.toFixed(digits) : "—";
};

const fmtPercent = (value) => (value === null || value === undefined ? "—" : `${Math.round(Number(value))}%`);

const fmtBytes = (bytes) => {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num < 0) return "—";
  const units = ["B", "KB", "MB", "GB", "TB", "PB"];
  let value = num;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(index >= 2 ? 1 : 0)} ${units[index]}`;
};

const fmtUptime = (seconds) => {
  const num = Number(seconds);
  if (!Number.isFinite(num) || num < 0) return "—";
  const days = Math.floor(num / 86400);
  const hours = Math.floor((num % 86400) / 3600);
  const minutes = Math.floor((num % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h ${minutes}m`;
  if (hours > 0) return `${hours}h ${minutes}m`;
  return `${minutes}m`;
};

const STYLES = `
  :host {
    display: block;
    min-height: 100%;
    background: var(--primary-background-color, #fafafa);
    color: var(--primary-text-color, #212121);
  }
  *, *::before, *::after { box-sizing: border-box; }
  .page { max-width: 1440px; margin: 0 auto; padding: 16px; }
  .topbar { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
  .brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .brand ha-icon { --mdc-icon-size: 36px; color: var(--primary-color, #03a9f4); flex: none; }
  .brand h1 { margin: 0; font-size: 24px; font-weight: 500; line-height: 1.2; }
  .brand .sub { color: var(--secondary-text-color, #727272); font-size: 13px; margin-top: 2px; overflow-wrap: anywhere; }
  .grow { flex: 1 1 auto; }
  .toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  select, input[type="number"], input[type="text"] {
    background: var(--card-background-color, #fff);
    color: var(--primary-text-color, #212121);
    border: 1px solid var(--divider-color, #e0e0e0);
    border-radius: 6px;
    padding: 7px 9px;
    font: inherit;
    font-size: 14px;
  }
  select:focus, input:focus { outline: 2px solid var(--primary-color, #03a9f4); outline-offset: 1px; }
  button {
    background: var(--card-background-color, #fff);
    color: var(--primary-text-color, #212121);
    border: 1px solid var(--divider-color, #e0e0e0);
    border-radius: 6px;
    padding: 7px 12px;
    font: inherit;
    font-size: 14px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    line-height: 1.2;
  }
  button:hover:not(:disabled) { border-color: var(--primary-color, #03a9f4); color: var(--primary-color, #03a9f4); }
  button.primary { background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  button.primary:hover:not(:disabled) { filter: brightness(1.05); color: var(--text-primary-color, #fff); }
  button.active { background: var(--primary-color, #03a9f4); border-color: var(--primary-color, #03a9f4); color: var(--text-primary-color, #fff); }
  button.danger { border-color: var(--error-color, #db4437); color: var(--error-color, #db4437); }
  button.small { padding: 4px 8px; font-size: 12px; }
  button:disabled { opacity: .45; cursor: not-allowed; }
  button ha-icon { --mdc-icon-size: 18px; pointer-events: none; }
  .card {
    background: var(--card-background-color, #fff);
    border-radius: var(--ha-card-border-radius, 12px);
    box-shadow: var(--ha-card-box-shadow, 0 2px 4px rgba(0, 0, 0, .12));
    border: 1px solid var(--ha-card-border-color, transparent);
    padding: 16px;
    min-width: 0;
  }
  .card-head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
  .card-head ha-icon { --mdc-icon-size: 22px; color: var(--primary-color, #03a9f4); flex: none; }
  .card-head h2 { margin: 0; font-size: 16px; font-weight: 500; flex: 1 1 auto; }
  .metric-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 16px; }
  .metric {
    background: var(--card-background-color, #fff);
    border-radius: var(--ha-card-border-radius, 12px);
    box-shadow: var(--ha-card-box-shadow, 0 2px 4px rgba(0, 0, 0, .12));
    padding: 12px 14px;
    min-width: 0;
  }
  .metric .top { display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color, #727272); font-size: 12px; }
  .metric .top ha-icon { --mdc-icon-size: 16px; }
  .metric .value { font-size: 22px; font-weight: 500; margin-top: 6px; line-height: 1.1; }
  .metric .value small { font-size: 13px; font-weight: 400; color: var(--secondary-text-color, #727272); }
  .layout { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; align-items: start; }
  .stack { display: grid; gap: 16px; }
  .alert { display: flex; gap: 10px; align-items: flex-start; padding: 12px 14px; border-radius: 8px; margin-bottom: 16px; font-size: 14px; line-height: 1.4; }
  .alert ha-icon { --mdc-icon-size: 20px; flex: none; margin-top: 1px; }
  .alert .grow { flex: 1 1 auto; }
  .alert.warn { background: color-mix(in srgb, var(--warning-color, #ffa600) 15%, transparent); color: var(--primary-text-color, #212121); border: 1px solid color-mix(in srgb, var(--warning-color, #ffa600) 45%, transparent); }
  .alert.error { background: color-mix(in srgb, var(--error-color, #db4437) 14%, transparent); border: 1px solid color-mix(in srgb, var(--error-color, #db4437) 45%, transparent); }
  .alert.ok { background: color-mix(in srgb, var(--success-color, #4caf50) 14%, transparent); border: 1px solid color-mix(in srgb, var(--success-color, #4caf50) 45%, transparent); }
  .alert button { background: transparent; border: none; padding: 2px; }
  .badge { display: inline-flex; align-items: center; gap: 5px; padding: 3px 9px; border-radius: 999px; font-size: 12px; background: var(--secondary-background-color, #f1f1f1); color: var(--primary-text-color, #212121); }
  .badge.ok { background: color-mix(in srgb, var(--success-color, #4caf50) 18%, transparent); }
  .badge.warn { background: color-mix(in srgb, var(--warning-color, #ffa600) 20%, transparent); }
  .badge.error { background: color-mix(in srgb, var(--error-color, #db4437) 18%, transparent); }
  .badge.auto { background: color-mix(in srgb, var(--success-color, #4caf50) 18%, transparent); }
  .badge.manual { background: color-mix(in srgb, var(--primary-color, #03a9f4) 18%, transparent); }
  .badge.kernel { background: color-mix(in srgb, var(--warning-color, #ffa600) 20%, transparent); }
  .fan-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 12px 0; }
  .fan-stat { background: var(--secondary-background-color, #f5f5f5); border-radius: 8px; padding: 8px 10px; }
  .fan-stat .label { font-size: 11px; color: var(--secondary-text-color, #727272); }
  .fan-stat .val { font-size: 16px; font-weight: 500; margin-top: 2px; }
  .preset-row { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0 14px; }
  .preset-row button { flex: 1 1 100px; justify-content: center; }
  .speed-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 4px; }
  input[type="range"] { flex: 1 1 140px; accent-color: var(--primary-color, #03a9f4); min-width: 80px; }
  .speed-label { min-width: 46px; text-align: right; font-variant-numeric: tabular-nums; font-weight: 500; }
  .curve-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .field { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .field label { font-size: 12px; color: var(--secondary-text-color, #727272); display: flex; align-items: center; gap: 4px; }
  .field label ha-icon { --mdc-icon-size: 15px; }
  .field input { width: 100%; }
  .field .unit { color: var(--secondary-text-color, #727272); font-size: 11px; }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 14px; }
  .actions button { flex: 1 1 130px; justify-content: center; }
  .hint { color: var(--secondary-text-color, #727272); font-size: 12px; line-height: 1.45; margin-top: 10px; }
  .row { display: flex; align-items: center; gap: 10px; padding: 9px 0; border-bottom: 1px solid var(--divider-color, #eee); }
  .row:last-child { border-bottom: none; }
  .row .main { flex: 1 1 auto; min-width: 0; }
  .row .name { font-size: 14px; font-weight: 500; overflow-wrap: anywhere; }
  .row .sub { font-size: 12px; color: var(--secondary-text-color, #727272); margin-top: 2px; overflow-wrap: anywhere; }
  .row .actions { margin: 0; flex: none; display: flex; gap: 6px; flex-wrap: nowrap; }
  .row .actions button { flex: none; }
  .disk { padding: 10px 0; border-bottom: 1px solid var(--divider-color, #eee); }
  .disk:last-child { border-bottom: none; }
  .disk-top { display: flex; justify-content: space-between; gap: 8px; font-size: 14px; margin-bottom: 6px; }
  .disk-top .mount { font-weight: 500; overflow-wrap: anywhere; }
  .bar { height: 8px; border-radius: 999px; background: var(--secondary-background-color, #eee); overflow: hidden; }
  .bar > div { height: 100%; border-radius: 999px; background: var(--primary-color, #03a9f4); }
  .bar > div.high { background: var(--error-color, #db4437); }
  .bar > div.mid { background: var(--warning-color, #ffa600); }
  .kv { display: grid; grid-template-columns: 150px minmax(0, 1fr); gap: 7px 12px; font-size: 13px; }
  .kv .k { color: var(--secondary-text-color, #727272); }
  .kv .v { overflow-wrap: anywhere; }
  .muted { color: var(--secondary-text-color, #727272); font-size: 13px; }
  .empty { text-align: center; padding: 48px 20px; }
  .empty ha-icon { --mdc-icon-size: 48px; color: var(--secondary-text-color, #727272); }
  .empty h2 { margin: 12px 0 6px; font-weight: 500; }
  .inline-form { display: flex; align-items: flex-end; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
  .inline-form .field { flex: 1 1 140px; }
  .inline-form .field input { width: 100%; }
  .inline-form button { flex: none; }
  .divider { border-top: 1px solid var(--divider-color, #eee); margin: 14px 0 4px; }
  @media (max-width: 640px) {
    .page { padding: 10px; }
    .brand h1 { font-size: 20px; }
    .curve-grid { grid-template-columns: 1fr; }
    .fan-stats { grid-template-columns: 1fr 1fr 1fr; }
    .kv { grid-template-columns: 110px minmax(0, 1fr); }
  }
`;

class OSManagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._entries = [];
    this._selectedEntryId = null;
    this._loaded = false;
    this._loading = false;
    this._error = "";
    this._message = null;
    this._busy = false;
    this._dragging = false;
    this._pendingRender = false;
    this._lastSig = "";
    this._timer = null;
  }

  connectedCallback() {
    if (!this._timer) {
      this._timer = setInterval(() => {
        if (this._hass && this.isConnected) this._refreshData(true);
      }, 60000);
    }
  }

  disconnectedCallback() {
    if (this._timer) {
      clearInterval(this._timer);
      this._timer = null;
    }
  }

  set hass(hass) {
    const firstHass = !this._hass;
    this._hass = hass;
    if (!firstHass) {
      if (this._isEditing()) {
        this._pendingRender = true;
        return;
      }
      const entry = this._selectedEntry();
      if (entry) {
        const sig = `${this._selectedEntryId}|${this._relevantSignature(entry)}`;
        if (sig === this._lastSig) return;
      }
    }
    if (!this._loaded && !this._loading) {
      this._loaded = true;
      this._refreshData(false);
      return;
    }
    this._scheduleRender();
  }

  set narrow(_value) {
    // Responsive layout already handles narrow screens.
  }

  _isEditing() {
    const el = this.shadowRoot?.activeElement;
    return !!el && ["INPUT", "SELECT", "TEXTAREA"].includes(el.tagName);
  }

  _selectedEntry() {
    return this._entries.find((entry) => entry.entry_id === this._selectedEntryId) || this._entries[0] || null;
  }

  _entityId(entry, domain, key) {
    return entry.entities?.[domain]?.[key] || null;
  }

  _state(entry, domain, key) {
    const entityId = this._entityId(entry, domain, key);
    return entityId ? this._hass?.states?.[entityId] : null;
  }

  _value(entry, domain, key, fallback = null) {
    const state = this._state(entry, domain, key);
    if (!state || ["unknown", "unavailable"].includes(state.state)) return fallback;
    return state.state;
  }

  _num(entry, domain, key, fallback = null) {
    const value = this._value(entry, domain, key, null);
    if (value === null) return fallback;
    const num = Number(value);
    return Number.isFinite(num) ? num : fallback;
  }

  _relevantSignature(entry) {
    const ids = [];
    for (const map of Object.values(entry.entities || {})) {
      for (const entityId of Object.values(map)) ids.push(entityId);
    }
    ids.sort();
    return ids
      .map((entityId) => {
        const state = this._hass?.states?.[entityId];
        if (!state) return `${entityId}:-`;
        const attrs = state.attributes || {};
        const extra = [
          attrs.ssid ?? "",
          Array.isArray(attrs.addresses) ? attrs.addresses.join(",") : "",
          attrs.admin_up ?? "",
          attrs.powered ?? "",
          attrs.available ?? "",
        ].join(":");
        return `${entityId}:${state.state}:${attrs.conflict ?? ""}:${attrs.preset_mode ?? ""}:${attrs.percentage ?? ""}:${attrs.raw_state ?? ""}:${extra}`;
      })
      .join("|");
  }

  _scheduleRender() {
    if (this._dragging) {
      this._pendingRender = true;
      return;
    }
    if (this._renderQueued) return;
    this._renderQueued = true;
    Promise.resolve().then(() => {
      this._renderQueued = false;
      this._render();
    });
  }

  async _refreshData(silent) {
    if (!this._hass || this._loading) return;
    this._loading = true;
    let err = "";
    let entries = [];
    try {
      const result = await this._hass.callWS({ type: `${DOMAIN}/panel_data` });
      entries = result?.entries || [];
    } catch (error) {
      err = this._err(error);
    }
    this._loading = false;
    if (err) {
      this._error = err;
    } else {
      this._error = "";
      this._entries = entries;
      if (!entries.some((entry) => entry.entry_id === this._selectedEntryId)) {
        this._selectedEntryId = entries[0]?.entry_id || null;
      }
    }
    if (!silent && err) this._setMessage(err, true);
    this._lastSig = "";
    this._render();
  }

  _setMessage(text, error = false) {
    this._message = text ? { text, error: Boolean(error) } : null;
    this._render();
  }

  _err(error) {
    if (!error) return "Unknown error";
    if (typeof error === "string") return error;
    if (error.message) return error.message;
    if (error.error?.message) return error.error.message;
    if (error.error) return String(error.error);
    if (error.code) return `${error.code}${error.details ? `: ${error.details}` : ""}`;
    try {
      return JSON.stringify(error);
    } catch (_err) {
      return String(error);
    }
  }

  _curveValue(entry, key, fallback) {
    const value = this._num(entry, "number", `curve_${key}`, null);
    if (value !== null) return Math.round(value);
    const settingsValue = entry.fan?.settings?.[key];
    return settingsValue ?? fallback;
  }

  _fanState(entry) {
    return this._state(entry, "fan", "fan");
  }

  _fanConflict(entry) {
    const fanState = this._fanState(entry);
    if (fanState?.attributes?.conflict !== undefined) return Boolean(fanState.attributes.conflict);
    return Boolean(entry.fan?.conflict);
  }

  _metric(label, value, icon) {
    return `<div class="metric">
      <div class="top"><ha-icon icon="${esc(icon)}"></ha-icon><span>${esc(label)}</span></div>
      <div class="value">${value}</div>
    </div>`;
  }

  _renderTopbar(entry) {
    const entries = this._entries;
    const selector =
      entries.length > 1
        ? `<select id="host-select" aria-label="Select host">
            ${entries
              .map(
                (item) =>
                  `<option value="${esc(item.entry_id)}" ${item.entry_id === this._selectedEntryId ? "selected" : ""}>${esc(item.title || item.host || item.entry_id)}</option>`
              )
              .join("")}
          </select>`
        : "";
    const hostname = this._value(entry, "sensor", "hostname", entry.title || entry.host || "") || "";
    const osName = this._value(entry, "sensor", "os_name", "") || "";
    const kernel = this._value(entry, "sensor", "kernel", "") || "";
    const subtitle = [hostname, osName, kernel].filter(Boolean).map(esc).join(" · ");
    return `<header class="topbar">
      <div class="brand">
        <ha-icon icon="mdi:server-cog"></ha-icon>
        <div>
          <h1>OS Manager</h1>
          <div class="sub">${subtitle || "Linux host"}</div>
        </div>
      </div>
      <div class="grow"></div>
      <div class="toolbar">
        ${selector}
        <button data-act="refresh" ${this._busy ? "disabled" : ""}><ha-icon icon="mdi:refresh"></ha-icon>Refresh</button>
      </div>
    </header>`;
  }

  _renderMessage() {
    let html = "";
    if (this._error && this._entries.length) {
      html += `<div class="alert error">
        <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
        <div class="grow">${esc(this._error)}</div>
      </div>`;
    }
    if (this._message) {
      html += `<div class="alert ${this._message.error ? "error" : "ok"}">
        <ha-icon icon="${this._message.error ? "mdi:alert-circle-outline" : "mdi:check-circle-outline"}"></ha-icon>
        <div class="grow">${esc(this._message.text)}</div>
        <button data-act="dismiss-msg" aria-label="Dismiss"><ha-icon icon="mdi:close"></ha-icon></button>
      </div>`;
    }
    return html;
  }

  _renderMetrics(entry) {
    const temp = this._num(entry, "sensor", "cpu_temperature");
    const cpu = this._num(entry, "sensor", "cpu_usage");
    const load1 = this._num(entry, "sensor", "load_1m");
    const memory = this._num(entry, "sensor", "memory_usage");
    const swap = this._num(entry, "sensor", "swap_usage");
    const uptime = this._num(entry, "sensor", "uptime");
    const rpm = this._num(entry, "sensor", "fan_rpm");
    const pwm = this._num(entry, "sensor", "fan_pwm");

    const tempText = temp === null ? "—" : `${fmtNumber(temp, 1)}<small> °C</small>`;
    const cpuText = cpu === null ? "—" : `${fmtNumber(cpu, 1)}<small> %</small>`;
    const loadText = load1 === null ? "—" : fmtNumber(load1, 2);
    const memText = memory === null ? "—" : `${fmtNumber(memory, 1)}<small> %</small>`;
    const swapText = swap === null ? "—" : `${fmtNumber(swap, 1)}<small> %</small>`;
    const uptimeText = uptime === null ? "—" : fmtUptime(uptime);
    const rpmText = rpm === null ? "—" : `${Math.round(rpm)}<small> RPM</small>`;
    const pwmText = pwm === null ? "—" : `${Math.round(pwm)}<small> %</small>`;

    return `<section class="metric-grid">
      ${this._metric("CPU temperature", tempText, "mdi:thermometer")}
      ${this._metric("CPU usage", cpuText, "mdi:cpu-64-bit")}
      ${this._metric("Load average 1m", loadText, "mdi:gauge")}
      ${this._metric("Memory usage", memText, "mdi:memory")}
      ${this._metric("Swap usage", swapText, "mdi:swap-horizontal")}
      ${this._metric("Uptime", uptimeText, "mdi:clock-outline")}
      ${this._metric("Fan speed", rpmText, "mdi:fan")}
      ${this._metric("Fan PWM", pwmText, "mdi:tune")}
    </section>`;
  }

  _renderFanCard(entry) {
    if (!entry.entities?.fan?.fan) {
      return `<section class="card">
        <div class="card-head"><ha-icon icon="mdi:fan"></ha-icon><h2>CPU fan</h2></div>
        <div class="muted">Fan control is disabled for this host. Enable it in the integration options.</div>
      </section>`;
    }
    const fanState = this._fanState(entry);
    const attrs = fanState?.attributes || {};
    const settings = attrs.settings || entry.fan?.settings || {};
    const mode = attrs.preset_mode || settings.mode || this._value(entry, "sensor", "fan_mode", "auto");
    const conflict = this._fanConflict(entry);
    const fanctlState = attrs.fanctl_state || this._value(entry, "sensor", "fanctl_service", null);
    const backstop = attrs.backstop_applied ?? entry.fan?.backstop_applied ?? false;
    const rpm = this._num(entry, "sensor", "fan_rpm");
    const pwm = this._num(entry, "sensor", "fan_pwm");
    const manualPct = Number.isFinite(Number(settings.manual_percentage)) ? Number(settings.manual_percentage) : 100;
    const speedValue = fanState?.attributes?.percentage ?? pwm ?? manualPct;
    const disabled = conflict || this._busy;

    const presets = [
      ["auto", "Auto curve", "mdi:chart-bell-curve"],
      ["manual", "Manual", "mdi:tune"],
      ["kernel", "Kernel", "mdi:chip"],
    ]
      .map(
        ([preset, label, icon]) => `<button data-act="fan-preset" data-preset="${preset}" class="${mode === preset ? "active" : ""}" ${disabled ? "disabled" : ""}>
          <ha-icon icon="${icon}"></ha-icon>${label}
        </button>`
      )
      .join("");

    const conflictNotice = conflict
      ? `<div class="alert warn" style="margin: 10px 0 0;">
          <ha-icon icon="mdi:alert-circle-outline"></ha-icon>
          <div class="grow"><strong>Host fanctl.service is active.</strong><br>
          OS Manager is not writing to the fan. Stop the host controller to let Home Assistant take over:
          <code>sudo systemctl stop fanctl.service</code></div>
        </div>`
      : "";

    return `<section class="card">
      <div class="card-head">
        <ha-icon icon="mdi:fan"></ha-icon>
        <h2>CPU fan</h2>
        <span class="badge ${esc(mode)}">${esc(mode)}</span>
      </div>
      <div class="fan-stats">
        <div class="fan-stat"><div class="label">Speed</div><div class="val">${rpm === null ? "—" : `${Math.round(rpm)} RPM`}</div></div>
        <div class="fan-stat"><div class="label">PWM</div><div class="val">${pwm === null ? "—" : fmtPercent(pwm)}</div></div>
        <div class="fan-stat"><div class="label">Host fanctl</div><div class="val">${esc(fanctlState ?? "unknown")}</div></div>
      </div>
      ${conflictNotice}
      <div class="preset-row">${presets}</div>
      <div class="speed-row">
        <input type="range" id="fan-speed" min="0" max="100" step="1" value="${Math.max(0, Math.min(100, Math.round(Number(speedValue) || 0)))}" ${disabled ? "disabled" : ""} aria-label="Manual fan speed">
        <span class="speed-label" id="fan-speed-label">${Math.round(Number(speedValue) || 0)}%</span>
        <button data-act="fan-speed" ${disabled ? "disabled" : ""}>Apply speed</button>
      </div>
      <div class="hint">
        Manual speed switches the fan to fixed PWM for the chosen percentage. The thermal backstop is ${backstop ? "applied" : "not applied"}; the kernel retains a 95 °C safety trip while OS Manager owns the fan.
      </div>
    </section>`;
  }

  _renderCurveCard(entry) {
    if (!entry.entities?.fan?.fan) return "";
    const conflict = this._fanConflict(entry);
    const fields = [
      ["temp_low", "Temperature low", "°C", 0, 150, "mdi:thermometer-low"],
      ["temp_high", "Temperature high", "°C", 0, 150, "mdi:thermometer-high"],
      ["speed_low", "Speed low", "%", 0, 100, "mdi:fan-chevron-down"],
      ["speed_high", "Speed high", "%", 0, 100, "mdi:fan-chevron-up"],
      ["interval", "Loop interval", "s", 1, 3600, "mdi:timer-outline"],
    ]
      .map(([key, label, unit, min, max, icon]) => {
        const fallback = key.startsWith("temp") ? 40 : key.startsWith("speed") ? (key.endsWith("low") ? 30 : 100) : 5;
        const value = this._curveValue(entry, key, fallback);
        return `<div class="field">
          <label for="curve-${key}"><ha-icon icon="${icon}"></ha-icon>${esc(label)} <span class="unit">(${esc(unit)})</span></label>
          <input id="curve-${key}" data-curve="${key}" type="number" min="${min}" max="${max}" step="1" value="${esc(value)}">
        </div>`;
      })
      .join("");

    return `<section class="card">
      <div class="card-head"><ha-icon icon="mdi:chart-bell-curve"></ha-icon><h2>Fan curve</h2></div>
      <div class="curve-grid">${fields}</div>
      <div class="actions">
        <button data-act="curve-save" ${this._busy ? "disabled" : ""}>Save curve</button>
        <button data-act="curve-auto" class="primary" ${conflict || this._busy ? "disabled" : ""}>Save &amp; enable auto</button>
      </div>
      <div class="hint">
        Speed is interpolated between temp low and temp high, rounded to 5%, increases immediately, and decreases only after the CPU cools by 2 °C. If temperature cannot be read, the fan runs at 100%.
      </div>
    </section>`;
  }

  _renderDisksCard(entry) {
    const sensorMap = entry.entities?.sensor || {};
    const rows = Object.entries(sensorMap)
      .filter(([key]) => key.startsWith("disk_"))
      .map(([key, entityId]) => {
        const state = this._hass?.states?.[entityId];
        const attrs = state?.attributes || {};
        const mount = attrs.mountpoint || key.slice(5);
        const percent = isNumericState(state?.state) ? Number(state.state) : null;
        const used = attrs.used_bytes;
        const total = attrs.total_bytes;
        const free = attrs.free_bytes;
        if (percent === null && used === undefined && total === undefined) return "";
        const width = Math.max(0, Math.min(100, percent ?? 0));
        const cls = width >= 85 ? "high" : width >= 70 ? "mid" : "";
        const detail = [
          used !== undefined ? `${fmtBytes(used)} used` : "",
          total !== undefined ? `of ${fmtBytes(total)}` : "",
          free !== undefined ? `${fmtBytes(free)} free` : "",
        ]
          .filter(Boolean)
          .join(" · ");
        return `<div class="disk">
          <div class="disk-top"><span class="mount">${esc(mount)}</span><strong>${percent === null ? "—" : `${fmtNumber(percent, 1)}%`}</strong></div>
          <div class="bar"><div class="${cls}" style="width:${width}%"></div></div>
          <div class="muted" style="margin-top:5px;font-size:12px;">${esc(detail)}</div>
        </div>`;
      })
      .filter(Boolean)
      .join("");
    return `<section class="card">
      <div class="card-head"><ha-icon icon="mdi:harddisk"></ha-icon><h2>Disk usage</h2></div>
      ${rows || `<div class="muted">No disk sensors configured. Add mounts in the integration options.</div>`}
    </section>`;
  }

  _renderServicesCard(entry) {
    const switchMap = entry.entities?.switch || {};
    const rows = Object.entries(switchMap)
      .filter(([key]) => key.startsWith("switch_"))
      .map(([key, entityId]) => {
        const state = this._hass?.states?.[entityId];
        const on = state?.state === "on";
        const serviceName = state?.attributes?.service || key.slice(7);
        const rawState = state?.attributes?.raw_state || state?.state || "unknown";
        return `<div class="row">
          <div class="main">
            <div class="name">${esc(serviceName)}</div>
            <div class="sub">${esc(rawState)}</div>
          </div>
          <div class="actions">
            <button class="small" data-act="service-start" data-entity="${esc(entityId)}" data-service="${esc(serviceName)}" ${on || this._busy ? "disabled" : ""}>Start</button>
            <button class="small danger" data-act="service-stop" data-entity="${esc(entityId)}" data-service="${esc(serviceName)}" ${!on || this._busy ? "disabled" : ""}>Stop</button>
            <button class="small" data-act="service-restart" data-service="${esc(serviceName)}" ${this._busy ? "disabled" : ""}>Restart</button>
          </div>
        </div>`;
      })
      .join("");
    return `<section class="card">
      <div class="card-head"><ha-icon icon="mdi:cog"></ha-icon><h2>Services</h2></div>
      ${rows || `<div class="muted">No services configured. Add services in the integration options.</div>`}
    </section>`;
  }

  _ifaceInfo(entry, key) {
    const state = this._state(entry, "sensor", key);
    const attrs = state?.attributes || {};
    return {
      state,
      attrs,
      exists: attrs.exists !== false,
      adminUp: attrs.admin_up,
      addresses: Array.isArray(attrs.addresses) ? attrs.addresses : [],
      ssid: attrs.ssid || "",
      operstate: attrs.operstate || "",
      entityId: this._entityId(entry, "switch", key),
    };
  }

  _inputValue(id) {
    const input = this.shadowRoot?.getElementById(id);
    return input ? String(input.value ?? "") : "";
  }

  _renderPowerCard(entry) {
    const schedState = this._state(entry, "sensor", "scheduled_shutdown");
    const schedActive = Boolean(schedState) && !["none", "unknown", "unavailable"].includes(schedState.state);
    let schedText = "No shutdown is scheduled.";
    if (schedActive) {
      const epoch = Number(schedState.attributes?.epoch);
      const when = Number.isFinite(epoch) ? new Date(epoch * 1000).toLocaleString() : schedState.state;
      schedText = `Shutdown scheduled for ${when}`;
    }
    return `<section class="card">
      <div class="card-head">
        <ha-icon icon="mdi:power"></ha-icon>
        <h2>Power</h2>
        <span class="badge ${schedActive ? "warn" : "ok"}">${schedActive ? "scheduled" : "idle"}</span>
      </div>
      <div class="actions">
        <button class="danger" data-act="power-shutdown" ${this._busy ? "disabled" : ""}><ha-icon icon="mdi:power"></ha-icon>Shutdown</button>
        <button data-act="power-restart" ${this._busy ? "disabled" : ""}><ha-icon icon="mdi:restart"></ha-icon>Restart</button>
      </div>
      <div class="hint">${esc(schedText)}</div>
      <div class="inline-form">
        <div class="field">
          <label for="shutdown-minutes"><ha-icon icon="mdi:timer-outline"></ha-icon>Delay <span class="unit">(minutes)</span></label>
          <input id="shutdown-minutes" type="number" min="1" max="10080" step="1" value="30" ${this._busy ? "disabled" : ""}>
        </div>
        <button data-act="schedule-shutdown" ${this._busy ? "disabled" : ""}>Schedule shutdown</button>
        ${schedActive ? `<button class="danger" data-act="cancel-shutdown" ${this._busy ? "disabled" : ""}>Cancel</button>` : ""}
      </div>
      <div class="hint">Shutdown and restart act immediately. Scheduled shutdown uses a transient systemd timer and can be cancelled before it fires.</div>
    </section>`;
  }

  _renderNetworkCard(entry) {
    const lan = this._ifaceInfo(entry, "network_lan");
    const wifi = this._ifaceInfo(entry, "network_wifi");
    const btState = this._state(entry, "sensor", "bluetooth");
    const btAttrs = btState?.attributes || {};
    const btAvailable = Boolean(btAttrs.available);
    const btPowered = btAttrs.powered === true;
    const btSwitch = this._entityId(entry, "switch", "bluetooth");
    const lanLabel = entry.lan_interface || "eth0";
    const wifiLabel = entry.wifi_interface || "wlan0";

    const ifaceRow = (title, icon, iface, info, kind) => {
      const details = [];
      if (kind === "wifi" && info.ssid) details.push(`SSID: ${info.ssid}`);
      if (info.addresses.length) details.push(info.addresses.join(", "));
      if (!info.exists) details.push("interface not found");
      else if (info.adminUp === false) details.push("administratively disabled");
      else details.push(info.operstate || "unknown");
      if (info.attrs.carrier === false) details.push("no carrier");
      const disableToggle = !info.exists || !info.entityId || this._busy;
      const toggleLabel = info.adminUp === false ? "Enable" : "Disable";
      const enableValue = info.adminUp === false ? "1" : "0";
      return `<div class="row">
        <div class="main">
          <div class="name"><ha-icon icon="${icon}" style="--mdc-icon-size:16px"></ha-icon> ${esc(title)} <span class="muted">(${esc(iface)})</span></div>
          <div class="sub">${esc(details.join(" · "))}</div>
        </div>
        <div class="actions">
          <button class="small" data-act="net-toggle" data-entity="${esc(info.entityId || "")}" data-enable="${enableValue}" data-kind="${esc(kind)}" data-iface="${esc(iface)}" ${disableToggle ? "disabled" : ""}>${toggleLabel}</button>
        </div>
      </div>`;
    };

    const btDetails = !btAvailable
      ? "Unavailable: BlueZ bluetoothctl and a Bluetooth adapter are required"
      : `Adapter ${btAttrs.adapter || "unknown"} · ${btPowered ? "powered on" : "powered off"}`;

    return `<section class="card">
      <div class="card-head"><ha-icon icon="mdi:lan-connect"></ha-icon><h2>Network &amp; Bluetooth</h2></div>
      ${ifaceRow("LAN", "mdi:ethernet", lanLabel, lan, "lan")}
      ${ifaceRow("WiFi", "mdi:wifi", wifiLabel, wifi, "wifi")}
      <div class="inline-form">
        <div class="field">
          <label for="wifi-ssid"><ha-icon icon="mdi:wifi-plus"></ha-icon>New WiFi SSID</label>
          <input id="wifi-ssid" type="text" maxlength="32" autocomplete="off" ${this._busy ? "disabled" : ""}>
        </div>
        <div class="field">
          <label for="wifi-password"><ha-icon icon="mdi:lock-outline"></ha-icon>Password <span class="unit">(empty for open)</span></label>
          <input id="wifi-password" type="password" maxlength="63" autocomplete="new-password" ${this._busy ? "disabled" : ""}>
        </div>
        <button data-act="wifi-connect" ${this._busy ? "disabled" : ""}>Connect WiFi</button>
      </div>
      <div class="hint">Connecting WiFi adds an OS Manager configuration file on the host (NetworkManager keyfile or netplan drop-in) and activates it on ${esc(wifiLabel)}. Existing host network files are preserved; the interface's current IP settings are retained.</div>
      <div class="divider"></div>
      <div class="row">
        <div class="main">
          <div class="name"><ha-icon icon="mdi:bluetooth" style="--mdc-icon-size:16px"></ha-icon> Bluetooth</div>
          <div class="sub">${esc(btDetails)}</div>
        </div>
        <div class="actions">
          <button class="small" data-act="bt-toggle" data-entity="${esc(btSwitch || "")}" data-enable="${btPowered ? "0" : "1"}" ${!btAvailable || this._busy || !btSwitch ? "disabled" : ""}>${btPowered ? "Disable" : "Enable"}</button>
        </div>
      </div>
      <div class="inline-form">
        <div class="field">
          <label for="bt-address"><ha-icon icon="mdi:bluetooth-connect"></ha-icon>New Bluetooth device <span class="unit">(MAC)</span></label>
          <input id="bt-address" type="text" placeholder="AA:BB:CC:DD:EE:FF" autocomplete="off" ${this._busy || !btAvailable ? "disabled" : ""}>
        </div>
        <button data-act="bt-connect" ${this._busy || !btAvailable ? "disabled" : ""}>Connect</button>
        <button data-act="bt-disconnect" ${this._busy || !btAvailable ? "disabled" : ""}>Disconnect</button>
      </div>
      <div class="hint">Bluetooth connect scans for the device, pairs it if needed, marks it trusted and connects it (just-works pairing; PIN-entry devices may need manual pairing). Disabling LAN or WiFi can disconnect the host from Home Assistant and SSH, so those actions ask for confirmation.</div>
    </section>`;
  }

  _renderSystemCard(entry) {
    const hostname = this._value(entry, "sensor", "hostname", "—");
    const osName = this._value(entry, "sensor", "os_name", "—");
    const kernel = this._value(entry, "sensor", "kernel", "—");
    const uptime = this._num(entry, "sensor", "uptime");
    const load1 = this._num(entry, "sensor", "load_1m");
    const load5 = this._num(entry, "sensor", "load_5m");
    const load15 = this._num(entry, "sensor", "load_15m");
    const fanctl = this._value(entry, "sensor", "fanctl_service", "—");
    const hwmon = entry.fan?.hwmon_name || "—";
    const load = [load1, load5, load15].every((v) => v !== null)
      ? `${fmtNumber(load1, 2)} / ${fmtNumber(load5, 2)} / ${fmtNumber(load15, 2)}`
      : "—";
    const rows = [
      ["Hostname", hostname],
      ["Address", entry.host || "—"],
      ["Operating system", osName],
      ["Kernel", kernel],
      ["Uptime", uptime === null ? "—" : fmtUptime(uptime)],
      ["Load average", load],
      ["Fan hwmon", hwmon],
      ["Host fanctl service", fanctl],
    ]
      .map(
        ([key, value]) =>
          `<div class="k">${esc(key)}</div><div class="v">${esc(value)}</div>`
      )
      .join("");
    return `<section class="card">
      <div class="card-head"><ha-icon icon="mdi:information-outline"></ha-icon><h2>Host details</h2></div>
      <div class="kv">${rows}</div>
    </section>`;
  }

  _render() {
    if (!this.shadowRoot) return;
    const entry = this._selectedEntry();
    if (!entry) {
      this.shadowRoot.innerHTML = `<style>${STYLES}</style>
        <div class="page">
          ${this._renderTopbar({ title: "", entry_id: "", entities: {} })}
          ${this._renderMessage()}
          ${this._error ? `<div class="alert error"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><div class="grow">${esc(this._error)}</div></div>` : ""}
          <section class="card empty">
            <ha-icon icon="mdi:server-off"></ha-icon>
            <h2>No OS Manager host configured</h2>
            <div class="muted">Add the OS Manager integration in <strong>Settings → Devices &amp; services</strong>, then refresh this panel.</div>
          </section>
        </div>`;
      this._bind({});
      return;
    }
    this._lastSig = `${this._selectedEntryId}|${this._relevantSignature(entry)}`;
    this.shadowRoot.innerHTML = `<style>${STYLES}</style>
      <div class="page">
        ${this._renderTopbar(entry)}
        ${this._renderMessage()}
        ${this._renderMetrics(entry)}
        <div class="layout">
          <div class="stack">
            ${this._renderFanCard(entry)}
            ${this._renderCurveCard(entry)}
          </div>
          <div class="stack">
            ${this._renderDisksCard(entry)}
            ${this._renderServicesCard(entry)}
          </div>
          <div class="stack">
            ${this._renderPowerCard(entry)}
            ${this._renderNetworkCard(entry)}
            ${this._renderSystemCard(entry)}
          </div>
        </div>
      </div>`;
    this._bind(entry);
  }

  _bind(entry) {
    const root = this.shadowRoot;
    const hostSelect = root.getElementById("host-select");
    if (hostSelect) {
      hostSelect.addEventListener("change", () => {
        this._selectedEntryId = hostSelect.value;
        this._message = null;
        this._lastSig = "";
        this._render();
      });
    }
    root.querySelectorAll("[data-act]").forEach((element) => {
      element.addEventListener("click", () => {
        this._onAction(element.dataset, entry);
      });
    });
    const range = root.getElementById("fan-speed");
    if (range) {
      const label = root.getElementById("fan-speed-label");
      range.addEventListener("pointerdown", () => {
        this._dragging = true;
      });
      const endDrag = () => {
        if (!this._dragging) return;
        this._dragging = false;
        if (this._pendingRender) {
          this._pendingRender = false;
          this._scheduleRender();
        }
      };
      range.addEventListener("pointerup", endDrag);
      range.addEventListener("pointercancel", endDrag);
      range.addEventListener("change", endDrag);
      range.addEventListener("input", () => {
        if (label) label.textContent = `${range.value}%`;
      });
    }
  }

  _readCurve() {
    const root = this.shadowRoot;
    const values = {};
    for (const key of ["temp_low", "temp_high", "speed_low", "speed_high", "interval"]) {
      const input = root.querySelector(`[data-curve="${key}"]`);
      if (!input) return { error: `Missing curve field: ${key}` };
      const value = Number.parseInt(input.value, 10);
      if (!Number.isFinite(value)) return { error: `Enter a valid number for ${key.replace("_", " ")}` };
      values[key] = value;
    }
    if (values.temp_low < 0 || values.temp_low > 150 || values.temp_high < 0 || values.temp_high > 150) {
      return { error: "Temperatures must be between 0 and 150 °C." };
    }
    if (values.temp_high <= values.temp_low) return { error: "Temperature high must be greater than temperature low." };
    if (values.speed_low < 0 || values.speed_low > 100 || values.speed_high < 0 || values.speed_high > 100) {
      return { error: "Fan speeds must be between 0 and 100%." };
    }
    if (values.interval < 1 || values.interval > 3600) return { error: "Loop interval must be between 1 and 3600 seconds." };
    return { values };
  }

  async _callService(domain, service, data, successText) {
    if (this._busy) return;
    this._busy = true;
    this._message = null;
    this._render();
    try {
      await this._hass.callService(domain, service, data);
      this._message = successText ? { text: successText, error: false } : null;
    } catch (error) {
      this._message = { text: this._err(error), error: true };
    } finally {
      this._busy = false;
      this._lastSig = "";
      this._render();
    }
  }

  async _onAction(dataset, entry) {
    const act = dataset.act;
    if (act === "dismiss-msg") {
      this._message = null;
      this._render();
      return;
    }
    if (act === "refresh") {
      await this._refreshData(false);
      return;
    }
    if (!entry || !entry.entry_id || this._busy) return;
    const entryId = entry.entry_id;

    if (act === "fan-preset") {
      const preset = dataset.preset;
      const fanId = this._entityId(entry, "fan", "fan");
      if (!fanId) return;
      await this._callService("fan", "set_preset_mode", { entity_id: fanId, preset_mode: preset }, `Fan mode set to ${preset}.`);
      return;
    }
    if (act === "fan-speed") {
      const fanId = this._entityId(entry, "fan", "fan");
      const range = this.shadowRoot.getElementById("fan-speed");
      if (!fanId || !range) return;
      const percentage = Number.parseInt(range.value, 10);
      await this._callService("fan", "set_percentage", { entity_id: fanId, percentage }, `Fan speed set to ${percentage}%.`);
      return;
    }
    if (act === "curve-save" || act === "curve-auto") {
      const parsed = this._readCurve();
      if (parsed.error) {
        this._setMessage(parsed.error, true);
        return;
      }
      const service = act === "curve-auto" ? "set_fan_auto" : "set_fan_curve";
      const data = { entry_id: entryId, ...parsed.values };
      await this._callService(DOMAIN, service, data, act === "curve-auto" ? "Fan curve saved and automatic mode enabled." : "Fan curve saved.");
      return;
    }
    if (act === "power-shutdown") {
      if (!window.confirm(`Shut down ${entry.title || "the host"} now?\n\nThis will stop all services on the host, including Home Assistant if it runs there.`)) return;
      await this._callService(DOMAIN, "shutdown", { entry_id: entryId }, "Shutdown requested.");
      return;
    }
    if (act === "power-restart") {
      if (!window.confirm(`Restart ${entry.title || "the host"} now?\n\nThis will interrupt all services on the host, including Home Assistant if it runs there.`)) return;
      await this._callService(DOMAIN, "restart", { entry_id: entryId }, "Restart requested.");
      return;
    }
    if (act === "schedule-shutdown") {
      const minutes = Number.parseInt(this._inputValue("shutdown-minutes"), 10);
      if (!Number.isFinite(minutes) || minutes < 1 || minutes > 10080) {
        this._setMessage("Enter a shutdown delay between 1 and 10080 minutes.", true);
        return;
      }
      if (!window.confirm(`Schedule shutdown of ${entry.title || "the host"} in ${minutes} minute${minutes === 1 ? "" : "s"}?`)) return;
      await this._callService(DOMAIN, "schedule_shutdown", { entry_id: entryId, minutes }, `Shutdown scheduled in ${minutes} minute${minutes === 1 ? "" : "s"}.`);
      return;
    }
    if (act === "cancel-shutdown") {
      await this._callService(DOMAIN, "cancel_shutdown", { entry_id: entryId }, "Scheduled shutdown cancelled.");
      return;
    }
    if (act === "net-toggle") {
      const entityId = dataset.entity;
      const kind = (dataset.kind || "interface").toUpperCase();
      const iface = dataset.iface || "";
      const enable = dataset.enable === "1";
      if (!entityId) return;
      if (!enable && !window.confirm(`Disable ${kind} interface ${iface} on ${entry.title || "the host"}?\n\nThis can disconnect the host from Home Assistant, SSH and network services.`)) return;
      await this._callService("switch", enable ? "turn_on" : "turn_off", { entity_id: entityId }, `${kind} interface ${iface} ${enable ? "enabled" : "disabled"}.`);
      return;
    }
    if (act === "wifi-connect") {
      const ssid = this._inputValue("wifi-ssid").trim();
      const password = this._inputValue("wifi-password");
      if (!ssid) {
        this._setMessage("Enter a WiFi SSID.", true);
        return;
      }
      await this._callService(DOMAIN, "connect_wifi", { entry_id: entryId, ssid, password }, `WiFi connection requested for ${ssid}.`);
      return;
    }
    if (act === "bt-toggle") {
      const entityId = dataset.entity;
      const enable = dataset.enable === "1";
      if (!entityId) return;
      await this._callService("switch", enable ? "turn_on" : "turn_off", { entity_id: entityId }, `Bluetooth ${enable ? "enabled" : "disabled"}.`);
      return;
    }
    if (act === "bt-connect" || act === "bt-disconnect") {
      const address = this._inputValue("bt-address").trim();
      if (!/^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$/.test(address)) {
        this._setMessage("Enter a Bluetooth MAC address like AA:BB:CC:DD:EE:FF.", true);
        return;
      }
      const service = act === "bt-connect" ? "connect_bluetooth" : "disconnect_bluetooth";
      const message = act === "bt-connect" ? `Bluetooth connection requested for ${address}.` : `Bluetooth disconnect requested for ${address}.`;
      await this._callService(DOMAIN, service, { entry_id: entryId, address }, message);
      return;
    }
    if (act === "service-start") {
      const entityId = dataset.entity;
      if (!entityId) return;
      await this._callService("switch", "turn_on", { entity_id: entityId }, `${dataset.service || "Service"} started.`);
      return;
    }
    if (act === "service-stop") {
      const entityId = dataset.entity;
      const name = dataset.service || "service";
      if (!entityId) return;
      if (!window.confirm(`Stop ${name} on ${entry.title || "the host"}?\n\nThis can interrupt services or your connection to the host.`)) return;
      await this._callService("switch", "turn_off", { entity_id: entityId }, `${name} stopped.`);
      return;
    }
    if (act === "service-restart") {
      const name = dataset.service || "service";
      if (!window.confirm(`Restart ${name} on ${entry.title || "the host"}?`)) return;
      await this._callService(DOMAIN, "service_action", { entry_id: entryId, service: name, action: "restart" }, `${name} restarted.`);
    }
  }
}

if (!customElements.get("os-manager-panel")) {
  customElements.define("os-manager-panel", OSManagerPanel);
}