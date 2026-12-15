/*
 * Room Heating – dashboard card and sidebar panel for the Room Heating
 * Schedule integration. No build step, no external libraries; follows the
 * Home Assistant theme through its CSS variables.
 *
 *   type: custom:room-heating-card
 *   title: Heizung          # optional
 *   rooms:                  # optional, status sensors in the wanted order
 *     - sensor.bad_status
 *   show_house: true        # optional, heating mode on top
 *   columns: 3              # optional
 */

const DOMAIN = "room_heating_schedule";
const VERSION = "0.4.0";
const SLOT = 15; // minutes per cell in the week editor
const SLOTS = (24 * 60) / SLOT;
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

const TEXT = {
  en: {
    title: "Heating",
    auto: "Auto",
    vacation: "Vacation",
    off: "Off",
    boost: "Boost",
    back: "Back to auto",
    until: "until",
    schedule: "Week schedule",
    save: "Save",
    reset: "Reset",
    close: "Close",
    saved: "Schedule saved",
    noRooms: "No rooms yet. Add rooms on the integration page.",
    dry: "Dry run – nothing is switched",
    party: "Party",
    guests: "Guests",
    days: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    hintPaint: "Drag to paint comfort times, drag again over a painted area to remove.",
    legend: [
      ["warm", "Comfort", "painted time, pre-heats on its own"],
      ["eco", "Home / Activity", "other times; activity while someone is in the room"],
      ["night", "Sleep", "via sleep sensor, detection or bedtime"],
    ],
    copyMon: "Mon → Tue–Fri",
    today: "Today",
    house: "House",
    demand: "heating rooms",
    window: "Window open",
    frost: "Frost protection",
    ventilate: "Ventilate",
    asleep: "Asleep",
    manual: "Changed by hand",
    vacationUntil: "back on",
  },
  de: {
    title: "Heizung",
    auto: "Auto",
    vacation: "Urlaub",
    off: "Aus",
    boost: "Boost",
    back: "Zurück auf Automatik",
    until: "bis",
    schedule: "Wochenplan",
    save: "Speichern",
    reset: "Zurücksetzen",
    close: "Schließen",
    saved: "Zeitplan gespeichert",
    noRooms: "Noch keine Räume. Lege Räume auf der Integrationsseite an.",
    dry: "Testmodus – es wird nichts geschaltet",
    party: "Party",
    guests: "Gäste",
    days: ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"],
    hintPaint: "Ziehen malt Komfortzeiten, erneutes Ziehen über eine bemalte Fläche löscht sie.",
    legend: [
      ["warm", "Komfort", "bemalte Zeit, heizt selbst vor"],
      ["eco", "Zu Hause / Aktivität", "übrige Zeiten; Aktivität, wenn jemand im Raum ist"],
      ["night", "Schlafen", "über Schlafsensor, Erkennung oder Schlafenszeit"],
    ],
    copyMon: "Mo → Di–Fr",
    today: "Heute",
    house: "Haus",
    demand: "Räume heizen",
    window: "Fenster offen",
    frost: "Frostschutz",
    ventilate: "Lüften",
    asleep: "Schläft",
    manual: "Von Hand geändert",
    vacationUntil: "zurück am",
  },
};

const ICONS = {
  living: "mdi:sofa-outline",
  kitchen: "mdi:silverware-fork-knife",
  bathroom: "mdi:shower",
  bedroom: "mdi:bed-outline",
  kids: "mdi:teddy-bear",
  office: "mdi:desk",
  hallway: "mdi:door",
  guest: "mdi:bed-double-outline",
  basement: "mdi:home-floor-negative-1",
  attic: "mdi:home-roof",
  garage: "mdi:garage-variant",
  other: "mdi:radiator",
};

const ACCENT = {
  comfort: "var(--rhc-warm)",
  boost: "var(--rhc-hot)",
  frost: "var(--rhc-cold)",
  activity: "var(--rhc-warm)",
  home: "var(--rhc-eco)",
  eco: "var(--rhc-eco)",
  sleep: "var(--rhc-night)",
  away: "var(--rhc-muted)",
  off: "var(--rhc-muted)",
};

// ------------------------------------------------------------------ helpers
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const num = (v) => {
  if (v === null || v === undefined || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

const fmt = (v, digits = 1) => {
  const n = num(v);
  return n === null ? "–" : n.toFixed(digits).replace(/\.0$/, "").replace(".", ",");
};

function clock(iso, lang) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString()
    ? time
    : `${d.toLocaleDateString(lang, { weekday: "short" })} ${time}`;
}

function parsePlan(text) {
  const slots = new Array(SLOTS).fill(false);
  if (!text || text.trim() === "-") return slots;
  const fill = (a, b) => {
    for (let i = Math.floor(a / SLOT); i < Math.ceil(b / SLOT); i++) slots[i] = true;
  };
  for (const part of text.split(/[,;\n]+/)) {
    const m = part.trim().match(/^(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})$/);
    if (!m) continue;
    const s = Number(m[1]) * 60 + Number(m[2]);
    const e = Number(m[3]) * 60 + Number(m[4]);
    if (e > s) fill(s, e);
    else {
      fill(s, 1440);
      fill(0, e);
    }
  }
  return slots;
}

function formatPlan(slots) {
  const out = [];
  let start = null;
  const hhmm = (m) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
  for (let i = 0; i <= SLOTS; i++) {
    const on = i < SLOTS && slots[i];
    if (on && start === null) start = i;
    if (!on && start !== null) {
      out.push(`${hhmm(start * SLOT)}-${hhmm(i * SLOT)}`);
      start = null;
    }
  }
  return out.join(", ");
}

function langOf(hass) {
  const l = (hass?.language || "en").slice(0, 2);
  return TEXT[l] ? l : "en";
}

/** Finds the integration's entities through the entity registry. */
class RoomData {
  constructor(hass) {
    this.hass = hass;
    this.reg = Object.values(hass?.entities || {}).filter((e) => e.platform === DOMAIN);
  }
  rooms(wanted) {
    const ids =
      Array.isArray(wanted) && wanted.length
        ? wanted
        : this.reg
            .filter((e) => e.translation_key === "reason" && !e.hidden)
            .map((e) => e.entity_id)
            .sort((a, b) => this.name(a).localeCompare(this.name(b)));
    return ids.filter((id) => this.hass.states[id]);
  }
  sibling(entityId, key) {
    const own = this.hass.entities?.[entityId];
    return this.reg.find((e) => own && e.device_id === own.device_id && e.translation_key === key)?.entity_id;
  }
  house(key) {
    return this.reg.find((e) => e.translation_key === key)?.entity_id;
  }
  name(entityId) {
    const reg = this.hass.entities?.[entityId];
    const dev = reg?.device_id ? this.hass.devices?.[reg.device_id] : undefined;
    return dev?.name_by_user || dev?.name || entityId;
  }
  stateText(entityId) {
    const st = entityId && this.hass.states[entityId];
    if (!st) return "";
    return this.hass.formatEntityState ? this.hass.formatEntityState(st) : st.state;
  }
}

function fire(node, type, detail) {
  node.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
}

// ------------------------------------------------------------------- styles
const BASE_STYLE = `
  :host {
    --rhc-warm: var(--state-climate-heat-color, #ff8100);
    --rhc-hot: var(--error-color, #db4437);
    --rhc-cold: var(--state-climate-cool-color, #2b9af9);
    --rhc-eco: var(--state-climate-auto-color, #4caf50);
    --rhc-night: #7e57c2;
    --rhc-muted: var(--disabled-color, #9e9e9e);
    --rhc-radius: var(--ha-card-border-radius, 12px);
    --rhc-surface: var(--card-background-color, var(--ha-card-background, #fff));
  }
  ha-icon { --mdc-icon-size: 20px; }
  button { font: inherit; color: inherit; }
  .seg-group { display: flex; background: var(--secondary-background-color); border-radius: 999px; padding: 3px; gap: 2px; }
  .seg { flex: 1; border: 0; background: transparent; padding: 8px 10px; border-radius: 999px; cursor: pointer; color: var(--primary-text-color); }
  .seg.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .pill { display: inline-flex; align-items: center; gap: 6px; border: 0; border-radius: 999px; padding: 8px 14px; cursor: pointer;
    background: var(--secondary-background-color); color: var(--primary-text-color); }
  .pill[disabled] { opacity: .5; cursor: default; }
  .pill.primary, .pill.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .pill.warm { background: var(--rhc-warm); color: #fff; }
  .muted { color: var(--secondary-text-color); }
  .note { display: flex; align-items: center; gap: 8px; font-size: 0.85rem; padding: 8px 12px; border-radius: 10px; cursor: pointer;
    background: color-mix(in srgb, var(--warning-color, #ffa600) 16%, transparent); }
`;

const CARD_STYLE = `
  ha-card { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  .top { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
  .title { font-size: 1.2rem; font-weight: 500; color: var(--primary-text-color); }
  .top .seg-group { min-width: 220px; }
  .rooms { display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr)); gap: 10px; }
  @media (max-width: 560px) { .rooms { grid-template-columns: 1fr 1fr; } }
  .tile { position: relative; border-radius: var(--rhc-radius); padding: 12px; display: flex; flex-direction: column; gap: 6px; cursor: pointer;
    background: color-mix(in srgb, var(--accent) 10%, var(--rhc-surface));
    border: 1px solid color-mix(in srgb, var(--accent) 30%, var(--divider-color, transparent)); }
  .head { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .head ha-icon.room { color: var(--accent); }
  .name { font-weight: 500; flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--primary-text-color); }
  .hint { color: var(--accent); --mdc-icon-size: 18px; }
  .hint.warn { color: var(--warning-color, #ffa600); }
  .current { font-size: 2rem; line-height: 1.1; font-weight: 400; color: var(--primary-text-color); }
  .current small { font-size: 1rem; color: var(--secondary-text-color); }
  .status { font-size: 0.8rem; color: var(--secondary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-height: 1em; }
  .stepper { display: flex; align-items: center; justify-content: space-between; gap: 4px; background: var(--secondary-background-color);
    border-radius: 999px; padding: 2px; }
  .stepper button { width: 36px; height: 36px; border-radius: 50%; border: 0; background: var(--rhc-surface); cursor: pointer;
    display: grid; place-items: center; color: var(--primary-text-color); box-shadow: 0 1px 2px rgba(0,0,0,.08); }
  .stepper .target { font-weight: 500; color: var(--accent); text-align: center; flex: 1; line-height: 1.1; }
  .stepper .target small { display: block; font-size: 0.65rem; font-weight: 400; color: var(--secondary-text-color); }
  .empty { color: var(--secondary-text-color); }
  .sheet-bg { position: fixed; inset: 0; background: rgba(0,0,0,.4); z-index: 10; display: flex; align-items: flex-end; justify-content: center; }
  @media (min-width: 700px) { .sheet-bg { align-items: center; } }
  .sheet { background: var(--rhc-surface); color: var(--primary-text-color); width: min(560px, 100%); max-height: 90vh; overflow: auto;
    border-radius: 16px 16px 0 0; padding: 18px; display: flex; flex-direction: column; gap: 14px; }
  @media (min-width: 700px) { .sheet { border-radius: 16px; } }
  .sheet h2 { margin: 0; font-size: 1.2rem; font-weight: 500; display: flex; align-items: center; gap: 8px; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 8px; }
  .fact { background: var(--secondary-background-color); border-radius: 10px; padding: 8px 10px; display: flex; gap: 6px; align-items: center; }
  .fact ha-icon { --mdc-icon-size: 16px; color: var(--secondary-text-color); }
  .tl { display: flex; flex-direction: column; gap: 3px; }
  .tl .track { position: relative; height: 12px; border-radius: 6px; background: var(--secondary-background-color); overflow: hidden; }
  .tl .blk { position: absolute; top: 0; bottom: 0; background: var(--rhc-warm); }
  .tl .now { position: absolute; top: -2px; bottom: -2px; width: 2px; background: var(--primary-text-color); }
  .tl .ticks { display: flex; justify-content: space-between; font-size: 0.65rem; color: var(--secondary-text-color); }
`;

function timeline(slotsOn) {
  const now = new Date();
  const minute = now.getHours() * 60 + now.getMinutes();
  const pct = (m) => `${((m / 1440) * 100).toFixed(2)}%`;
  let html = "";
  let start = null;
  for (let i = 0; i <= SLOTS; i++) {
    const on = i < SLOTS && slotsOn[i];
    if (on && start === null) start = i;
    if (!on && start !== null) {
      html += `<div class="blk" style="left:${pct(start * SLOT)};width:${pct((i - start) * SLOT)}"></div>`;
      start = null;
    }
  }
  return `<div class="tl"><div class="track">${html}<div class="now" style="left:${pct(minute)}"></div></div>
    <div class="ticks"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div></div>`;
}

// ===================================================================== card
class RoomHeatingCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._pending = {}; // statusId -> {value, timer}
    this._detail = null;
    this._sig = "";
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        { name: "rooms", selector: { entity: { multiple: true, filter: { integration: DOMAIN, domain: "sensor" } } } },
        { name: "show_house", selector: { boolean: {} } },
        { name: "columns", selector: { number: { min: 1, max: 4, mode: "box" } } },
      ],
    };
  }

  static getStubConfig() {
    return { show_house: true };
  }

  setConfig(config) {
    this._config = { show_house: true, columns: 3, ...config };
    this._sig = "";
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const sig = this._signature();
    if (sig !== this._sig) {
      this._sig = sig;
      this._render();
    }
  }

  getCardSize() {
    if (!this._hass) return 3;
    return 1 + Math.ceil(new RoomData(this._hass).rooms(this._config.rooms).length / 2) * 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  _signature() {
    const d = new RoomData(this._hass);
    const parts = [this._hass.language];
    const ids = [...d.rooms(this._config.rooms), d.house("heating_mode"), d.house("heat_source"), d.house("dry_run")];
    for (const id of ids) {
      const st = id && this._hass.states[id];
      if (st) parts.push(id, st.last_updated);
    }
    if (this._detail) {
      for (const key of ["boost", "guests"]) {
        const id = d.sibling(this._detail, key);
        if (id && this._hass.states[id]) parts.push(id, this._hass.states[id].last_updated);
      }
    }
    return parts.join("|");
  }

  _call(domain, service, data) {
    return this._hass
      .callService(domain, service, data)
      .catch((err) => fire(this, "hass-notification", { message: err?.message || String(err) }));
  }

  _step(statusId, dir) {
    const a = this._hass.states[statusId]?.attributes || {};
    const step = num(a.temp_step) || 0.5;
    const min = num(a.min_temp) ?? 5;
    const max = num(a.max_temp) ?? 30;
    const pending = this._pending[statusId];
    const base = pending ? pending.value : num(a.target_temperature) ?? 20;
    const value = Math.min(max, Math.max(min, Math.round((base + dir * step) / step) * step));
    if (pending) clearTimeout(pending.timer);
    const timer = setTimeout(() => {
      delete this._pending[statusId];
      this._call(DOMAIN, "set_temperature", {
        entity_id: statusId,
        temperature: value,
        duration: a.hold_minutes || 120,
      });
    }, 1200);
    this._pending[statusId] = { value, timer };
    this._render();
  }

  _onClick(ev) {
    const el = ev.target.closest("[data-a]");
    const tile = ev.target.closest(".tile");
    if (!el && tile) {
      this._detail = tile.dataset.room;
      this._render();
      return;
    }
    if (!el) return;
    ev.stopPropagation();
    const { a, e, o } = el.dataset;
    if (a === "mode") this._call("select", "select_option", { entity_id: e, option: o });
    if (a === "minus") this._step(e, -1);
    if (a === "plus") this._step(e, +1);
    if (a === "press") this._call("button", "press", { entity_id: e });
    if (a === "toggle") this._call("switch", "toggle", { entity_id: e });
    if (a === "more") fire(this, "hass-more-info", { entityId: e });
    if (a === "close") {
      this._detail = null;
      this._render();
    }
    if (a === "panel") {
      this._detail = null;
      history.pushState(null, "", "/room-heating");
      window.dispatchEvent(new CustomEvent("location-changed"));
    }
  }

  _hintOf(a, t) {
    if (a.window_open) return ["mdi:window-open-variant", t.window, "warn"];
    if (a.frost_active) return ["mdi:snowflake-alert", t.frost, "warn"];
    if (a.ventilate) return ["mdi:water-percent-alert", t.ventilate, "warn"];
    if (a.preset === "boost") return ["mdi:fire", t.boost, ""];
    if (a.auto_resumes) return ["mdi:hand-back-right-outline", t.manual, ""];
    if (a.asleep) return ["mdi:weather-night", t.asleep, ""];
    return null;
  }

  _render() {
    if (!this._hass) return;
    const t = TEXT[langOf(this._hass)];
    const lang = this._hass.language || "en";
    const d = new RoomData(this._hass);
    const rooms = d.rooms(this._config.rooms);
    const cols = Math.max(1, Math.min(4, Number(this._config.columns) || 3));
    const modeId = d.house("heating_mode");
    const mode = modeId && this._hass.states[modeId]?.state;
    const dryId = d.house("dry_run");
    const dry = dryId && this._hass.states[dryId]?.state === "on";
    const srcId = d.house("heat_source");
    const src = srcId && this._hass.states[srcId]?.state;
    const title = this._config.title ?? t.title;

    const top =
      this._config.show_house !== false
        ? `<div class="top">
            <div class="title">${esc(title)}</div>
            ${modeId ? `<div class="seg-group">${["auto", "vacation", "off"].map((m) => `<button class="seg ${mode === m ? "on" : ""}" data-a="mode" data-e="${esc(modeId)}" data-o="${m}">${esc(t[m])}</button>`).join("")}</div>` : ""}
          </div>
          ${src === "fault" ? `<div class="note" data-a="more" data-e="${esc(srcId)}"><ha-icon icon="mdi:alert"></ha-icon>${esc(d.stateText(srcId))}</div>` : ""}
          ${dry ? `<div class="note" data-a="more" data-e="${esc(dryId)}"><ha-icon icon="mdi:test-tube"></ha-icon>${esc(t.dry)}</div>` : ""}`
        : title
          ? `<div class="title">${esc(title)}</div>`
          : "";

    const tiles = rooms
      .map((id) => {
        const a = this._hass.states[id].attributes || {};
        const accent = ACCENT[a.preset] || "var(--rhc-eco)";
        const hint = this._hintOf(a, t);
        const pending = this._pending[id];
        const target = pending ? pending.value : a.target_temperature;
        const sub = a.auto_resumes ? `${t.until} ${clock(a.auto_resumes, lang)}` : "";
        return `<div class="tile" data-room="${esc(id)}" style="--accent:${accent}">
          <div class="head">
            <ha-icon class="room" icon="${ICONS[a.room_type] || ICONS.other}"></ha-icon>
            <span class="name">${esc(d.name(id))}</span>
            ${hint ? `<ha-icon class="hint ${hint[2]}" icon="${hint[0]}" title="${esc(hint[1])}"></ha-icon>` : ""}
          </div>
          <div class="current">${fmt(a.current_temperature)}<small> °C</small></div>
          <div class="status">${esc(d.stateText(id))}</div>
          <div class="stepper">
            <button data-a="minus" data-e="${esc(id)}" aria-label="-"><ha-icon icon="mdi:minus"></ha-icon></button>
            <div class="target">${fmt(target)} °C${sub ? `<small>${esc(sub)}</small>` : ""}</div>
            <button data-a="plus" data-e="${esc(id)}" aria-label="+"><ha-icon icon="mdi:plus"></ha-icon></button>
          </div>
        </div>`;
      })
      .join("");

    this.shadowRoot.innerHTML = `<style>${BASE_STYLE}${CARD_STYLE}</style>
      <ha-card>
        ${top}
        ${rooms.length ? `<div class="rooms" style="--cols:${cols}">${tiles}</div>` : `<div class="empty">${esc(t.noRooms)}</div>`}
        ${this._detail && this._hass.states[this._detail] ? this._renderDetail(this._detail, d, t, lang) : ""}
      </ha-card>`;
    this.shadowRoot.querySelector("ha-card").addEventListener("click", (ev) => this._onClick(ev));
    const bg = this.shadowRoot.querySelector(".sheet-bg");
    if (bg)
      bg.addEventListener("click", (ev) => {
        if (ev.target === bg) {
          this._detail = null;
          this._render();
        }
      });
  }

  _renderDetail(id, d, t, lang) {
    const a = this._hass.states[id].attributes || {};
    const boost = d.sibling(id, "boost");
    const back = d.sibling(id, "back_to_auto");
    const guests = d.sibling(id, "guests");
    const guestsOn = guests && this._hass.states[guests]?.state === "on";
    const today = (new Date().getDay() + 6) % 7;
    const facts = [
      ["mdi:thermometer", `${fmt(a.current_temperature)} °C`],
      num(a.humidity) !== null ? ["mdi:water-percent", `${fmt(a.humidity, 0)} %`] : null,
      a.next_change ? ["mdi:clock-outline", clock(a.next_change, lang)] : null,
      num(a.comfort_share_today) !== null ? ["mdi:chart-donut", `${fmt(a.comfort_share_today, 0)} %`] : null,
    ].filter(Boolean);
    return `<div class="sheet-bg"><div class="sheet" style="--accent:${ACCENT[a.preset] || "var(--rhc-eco)"}">
      <h2><ha-icon icon="${ICONS[a.room_type] || ICONS.other}"></ha-icon>${esc(d.name(id))}</h2>
      <div class="muted" data-a="more" data-e="${esc(id)}">${esc(d.stateText(id))}</div>
      <div class="facts">${facts.map(([i, v]) => `<div class="fact"><ha-icon icon="${i}"></ha-icon><span>${esc(v)}</span></div>`).join("")}</div>
      <div><div class="muted" style="font-size:.8rem;margin-bottom:4px">${esc(t.today)}</div>${timeline(parsePlan((a.plan_week || [])[today] || ""))}</div>
      <div class="row">
        ${boost ? `<button class="pill warm" data-a="press" data-e="${esc(boost)}"><ha-icon icon="mdi:fire"></ha-icon>${esc(t.boost)}</button>` : ""}
        ${back ? `<button class="pill" data-a="press" data-e="${esc(back)}"><ha-icon icon="mdi:refresh-auto"></ha-icon>${esc(t.back)}</button>` : ""}
        ${guests && this._hass.states[guests] ? `<button class="pill ${guestsOn ? "on" : ""}" data-a="toggle" data-e="${esc(guests)}"><ha-icon icon="mdi:account-multiple"></ha-icon>${esc(t.guests)}</button>` : ""}
      </div>
      <div class="row">
        <button class="pill" data-a="panel"><ha-icon icon="mdi:calendar-week"></ha-icon>${esc(t.schedule)}</button>
        <button class="pill" data-a="more" data-e="${esc(a.climate_entity)}"><ha-icon icon="mdi:thermostat"></ha-icon>Thermostat</button>
        <span style="flex:1"></span>
        <button class="pill" data-a="close">${esc(t.close)}</button>
      </div>
    </div></div>`;
  }
}

// ==================================================================== panel
const PANEL_STYLE = `
  :host { display: block; min-height: 100vh; background: var(--primary-background-color); color: var(--primary-text-color); }
  .toolbar { display: flex; align-items: center; gap: 8px; height: var(--header-height, 56px); padding: 0 12px;
    background: var(--app-header-background-color, var(--primary-color)); color: var(--app-header-text-color, #fff); }
  .toolbar .t { font-size: 1.25rem; }
  .wrap { max-width: 1100px; margin: 0 auto; padding: 16px; display: flex; flex-direction: column; gap: 16px; }
  .box { background: var(--rhc-surface); border-radius: var(--rhc-radius); padding: 16px; box-shadow: var(--ha-card-box-shadow, none);
    border: var(--ha-card-border-width, 1px) solid var(--ha-card-border-color, var(--divider-color, #e0e0e0)); display: flex; flex-direction: column; gap: 12px; }
  h2 { margin: 0; font-size: 1.1rem; font-weight: 500; }
  .chips, .roompick { display: flex; gap: 8px; flex-wrap: wrap; }
  .grid { display: grid; grid-template-columns: 30px repeat(${SLOTS}, minmax(0, 1fr)); row-gap: 5px; user-select: none; touch-action: none; }
  .grid .day { font-size: 0.8rem; color: var(--secondary-text-color); align-self: center; }
  .grid .c { height: 30px; background: var(--secondary-background-color); cursor: crosshair; }
  .grid .c.h { box-shadow: inset 1px 0 0 color-mix(in srgb, var(--primary-text-color) 15%, transparent); }
  .grid .c.on { background: var(--rhc-warm); }
  .grid .c.first { border-radius: 6px 0 0 6px; }
  .grid .c.last { border-radius: 0 6px 6px 0; }
  .hours { display: grid; grid-template-columns: 30px repeat(24, minmax(0, 1fr)); font-size: 0.65rem; color: var(--secondary-text-color); }
  .actions { display: flex; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
  .legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 0.8rem; color: var(--secondary-text-color); }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .legend b { color: var(--primary-text-color); font-weight: 500; }
  .sw { width: 14px; height: 14px; border-radius: 4px; display: inline-block; }
  .sw.warm { background: var(--rhc-warm); }
  .sw.eco { background: var(--secondary-background-color); box-shadow: inset 0 0 0 1px var(--divider-color, #ccc); }
  .sw.night { background: var(--rhc-night); }
  .sum { font-size: 0.75rem; color: var(--secondary-text-color); line-height: 1.5; }
`;

class RoomHeatingPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._room = null;
    this._draft = null;
    this._dirty = false;
    this._paint = null;
    this._built = false;
  }

  set narrow(v) {
    this._narrow = v;
    if (this._menu) this._menu.narrow = v;
  }

  set panel(_v) {}

  set hass(hass) {
    this._hass = hass;
    if (!this._built) this._build();
    this._card.hass = hass;
    this._menu.hass = hass;
    this._menu.narrow = this._narrow;
    if (!this._dirty && this._paint === null) this._renderEditor();
    this._renderHouse();
  }

  _build() {
    this._built = true;
    const t = TEXT[langOf(this._hass)];
    this.shadowRoot.innerHTML = `<style>${BASE_STYLE}${PANEL_STYLE}</style>
      <div class="toolbar"><ha-menu-button></ha-menu-button><span class="t">${esc(t.title)}</span></div>
      <div class="wrap">
        <div id="card"></div>
        <div class="box" id="house"></div>
        <div class="box" id="editor"></div>
      </div>`;
    this._menu = this.shadowRoot.querySelector("ha-menu-button");
    this._card = document.createElement("room-heating-card");
    this._card.setConfig({ show_house: true, columns: 4 });
    this.shadowRoot.querySelector("#card").appendChild(this._card);
    const editor = this.shadowRoot.querySelector("#editor");
    editor.addEventListener("click", (ev) => this._onEditorClick(ev));
    editor.addEventListener("pointerdown", (ev) => this._onPaint(ev, true));
    editor.addEventListener("pointermove", (ev) => this._onPaint(ev, false));
    window.addEventListener("pointerup", () => {
      if (this._paint !== null) {
        this._paint = null;
        this._renderEditor();
      }
    });
    this.shadowRoot.querySelector("#house").addEventListener("click", (ev) => {
      const el = ev.target.closest("[data-a]");
      if (!el) return;
      if (el.dataset.a === "toggle") this._hass.callService("switch", "toggle", { entity_id: el.dataset.e });
      if (el.dataset.a === "more") fire(this, "hass-more-info", { entityId: el.dataset.e });
    });
  }

  _renderHouse() {
    const box = this.shadowRoot.querySelector("#house");
    if (!box) return;
    const t = TEXT[langOf(this._hass)];
    const d = new RoomData(this._hass);
    const lang = this._hass.language || "en";
    const chip = (key, icon, label, toggle = false) => {
      const id = d.house(key);
      if (!id || !this._hass.states[id]) return "";
      const on = this._hass.states[id].state === "on";
      return `<button class="pill ${toggle && on ? "on" : ""}" data-a="${toggle ? "toggle" : "more"}" data-e="${esc(id)}"><ha-icon icon="${icon}"></ha-icon>${esc(label)}</button>`;
    };
    const demand = d.house("heat_demand");
    const outdoor = d.house("outdoor_mean");
    const vac = d.house("vacation_until");
    const vacState = vac && this._hass.states[vac]?.state;
    box.innerHTML = `<h2>${esc(t.house)}</h2><div class="chips">
      ${chip("party", "mdi:party-popper", t.party, true)}
      ${chip("heat_source", "mdi:water-boiler", d.stateText(d.house("heat_source")))}
      ${demand ? chip("heat_demand", "mdi:fire", `${this._hass.states[demand]?.state ?? 0} ${t.demand}`) : ""}
      ${outdoor ? chip("outdoor_mean", "mdi:thermometer", `${fmt(this._hass.states[outdoor]?.state)} °C`) : ""}
      ${vac ? chip("vacation_until", "mdi:airplane-landing", vacState && !["unknown", "unavailable"].includes(vacState) ? `${t.vacationUntil} ${clock(vacState, lang)}` : t.vacation) : ""}
      ${chip("house_state", "mdi:home-account", d.stateText(d.house("house_state")))}
    </div>`;
  }

  _editableRooms() {
    return new RoomData(this._hass).rooms().filter((id) => this._hass.states[id]?.attributes?.plan_source !== "entity");
  }

  _loadDraft() {
    const week = this._hass.states[this._room]?.attributes?.fixed_week || [];
    this._draft = DAYS.map((_d, i) => parsePlan(week[i] || ""));
    this._dirty = false;
  }

  _renderEditor() {
    const box = this.shadowRoot.querySelector("#editor");
    if (!box) return;
    const t = TEXT[langOf(this._hass)];
    const d = new RoomData(this._hass);
    const rooms = this._editableRooms();
    if (!rooms.length) {
      box.innerHTML = `<h2>${esc(t.schedule)}</h2><div class="muted">${esc(t.noRooms)}</div>`;
      return;
    }
    if (!this._room || !rooms.includes(this._room)) {
      this._room = rooms[0];
      this._draft = null;
    }
    if (!this._draft) this._loadDraft();
    const cells = this._draft
      .map((slots, di) => {
        let row = `<div class="day">${esc(t.days[di])}</div>`;
        for (let i = 0; i < SLOTS; i++) {
          const on = slots[i];
          const first = on && (i === 0 || !slots[i - 1]);
          const last = on && (i === SLOTS - 1 || !slots[i + 1]);
          row += `<div class="c${on ? " on" : ""}${i % 4 === 0 ? " h" : ""}${first ? " first" : ""}${last ? " last" : ""}" data-d="${di}" data-s="${i}"></div>`;
        }
        return row;
      })
      .join("");
    const hours = `<span></span>${Array.from({ length: 24 }, (_, h) => `<span>${h % 3 === 0 ? h : ""}</span>`).join("")}`;
    box.innerHTML = `<h2>${esc(t.schedule)}</h2>
      <div class="roompick">${rooms
        .map((id) => `<button class="pill ${id === this._room ? "primary" : ""}" data-a="room" data-e="${esc(id)}"><ha-icon icon="${ICONS[this._hass.states[id].attributes.room_type] || ICONS.other}"></ha-icon>${esc(d.name(id))}</button>`)
        .join("")}</div>
      <div class="muted" style="font-size:.8rem">${esc(t.hintPaint)}</div>
      <div class="hours">${hours}</div>
      <div class="grid">${cells}</div>
      <div class="legend">${t.legend.map(([c, n, d]) => `<span><i class="sw ${c}"></i><b>${esc(n)}</b> ${esc(d)}</span>`).join("")}</div>
      <div class="sum">${this._draft.map((s, i) => `<b>${t.days[i]}</b> ${formatPlan(s) || "–"}`).join(" · ")}</div>
      <div class="actions">
        <button class="pill" data-a="copy">${esc(t.copyMon)}</button>
        <button class="pill" data-a="reset">${esc(t.reset)}</button>
        <button class="pill primary" data-a="save" ${this._dirty ? "" : "disabled"}>${esc(t.save)}</button>
      </div>`;
  }

  _onPaint(ev, start) {
    let cell = ev.target.closest?.(".c");
    if (!start) {
      if (this._paint === null) return;
      const hit = this.shadowRoot.elementFromPoint?.(ev.clientX, ev.clientY);
      cell = hit?.closest?.(".c");
    }
    if (!cell) return;
    const di = Number(cell.dataset.d);
    const si = Number(cell.dataset.s);
    if (start) {
      ev.preventDefault();
      this._paint = !this._draft[di][si];
    }
    if (this._draft[di][si] !== this._paint) {
      this._draft[di][si] = this._paint;
      this._dirty = true;
      cell.classList.toggle("on", this._paint);
    }
  }

  async _onEditorClick(ev) {
    const el = ev.target.closest("[data-a]");
    if (!el || el.disabled) return;
    const a = el.dataset.a;
    if (a === "room") {
      this._room = el.dataset.e;
      this._draft = null;
      this._dirty = false;
    }
    if (a === "reset") {
      this._draft = null;
      this._dirty = false;
    }
    if (a === "copy") {
      for (let i = 1; i < 5; i++) this._draft[i] = [...this._draft[0]];
      this._dirty = true;
    }
    if (a === "save") await this._save();
    this._renderEditor();
  }

  async _save() {
    const texts = this._draft.map(formatPlan);
    const weekdays = texts[0];
    const weekend = texts[5];
    const data = { entity_id: this._room, weekdays, weekend };
    DAYS.forEach((day, i) => {
      const group = i < 5 ? weekdays : weekend;
      data[day] = texts[i] === group ? "" : texts[i] || "-";
    });
    try {
      await this._hass.callService(DOMAIN, "set_schedule", data);
      fire(this, "hass-notification", { message: TEXT[langOf(this._hass)].saved });
      this._draft = null;
      this._dirty = false;
    } catch (err) {
      fire(this, "hass-notification", { message: err?.message || String(err) });
    }
  }
}

if (!customElements.get("room-heating-card")) {
  customElements.define("room-heating-card", RoomHeatingCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "room-heating-card",
    name: "Room Heating",
    description: "All rooms at a glance: temperature, - / + for two hours, heating mode.",
    preview: true,
    documentationURL: "https://github.com/edethio/ha-room-heating-schedule",
  });
  console.info(`%c ROOM-HEATING %c ${VERSION} `, "background:#ff7a1a;color:#fff;border-radius:3px 0 0 3px", "");
}
if (!customElements.get("room-heating-panel")) {
  customElements.define("room-heating-panel", RoomHeatingPanel);
}
