/*
 * Room Heating Card – dashboard card shipped with the Room Heating Schedule
 * integration. No build step, no external libraries: a plain web component
 * that follows the Home Assistant theme through its CSS variables.
 *
 *   type: custom:room-heating-card
 *   title: Heizung          # optional
 *   rooms:                  # optional, status sensors in the wanted order
 *     - sensor.bad_status
 *   show_house: true        # optional, header with heating mode
 *   columns: 2              # optional, rooms per row on wide screens
 */

const DOMAIN = "room_heating_schedule";
const VERSION = "0.2.0";

const TEXT = {
  en: {
    title: "Heating",
    auto: "Automatic",
    vacation: "Vacation",
    off: "Off",
    boost: "Boost",
    back: "Auto",
    edit: "Schedule",
    save: "Save",
    cancel: "Cancel",
    adopt: "Adopt learned",
    weekdays: "Mon–Fri",
    weekend: "Sat–Sun",
    next: "next change",
    until: "auto again",
    demand: "rooms heating",
    dry: "Dry run: nothing is switched",
    occupied: "occupied",
    asleep: "asleep",
    window: "window open",
    ventilate: "ventilate",
    learned: "learned",
    suggestion: "suggestion",
    noRooms: "No rooms found. Add rooms on the integration page.",
    hint: "Times like 06:00-08:00, 18:30-22:00",
    suggested: "suggested",
    comfort: "comfort",
    eco: "eco",
    sleep: "sleep",
  },
  de: {
    title: "Heizung",
    auto: "Automatik",
    vacation: "Urlaub",
    off: "Aus",
    boost: "Boost",
    back: "Auto",
    edit: "Zeitplan",
    save: "Speichern",
    cancel: "Abbrechen",
    adopt: "Gelerntes übernehmen",
    weekdays: "Mo–Fr",
    weekend: "Sa–So",
    next: "nächster Wechsel",
    until: "Automatik ab",
    demand: "Räume heizen",
    dry: "Testmodus: es wird nichts geschaltet",
    occupied: "belegt",
    asleep: "schläft",
    window: "Fenster offen",
    ventilate: "lüften",
    learned: "gelernt",
    suggestion: "Vorschlag",
    noRooms: "Keine Räume gefunden. Lege Räume auf der Integrationsseite an.",
    hint: "Zeiten wie 06:00-08:00, 18:30-22:00",
    suggested: "empfohlen",
    comfort: "Komfort",
    eco: "Eco",
    sleep: "Schlafen",
  },
};

const ICONS = {
  living: "mdi:sofa",
  kitchen: "mdi:silverware-fork-knife",
  bathroom: "mdi:shower",
  bedroom: "mdi:bed",
  kids: "mdi:teddy-bear",
  office: "mdi:desk",
  hallway: "mdi:door",
  guest: "mdi:bed-double-outline",
  other: "mdi:radiator",
};

const PRESET_COLOR = {
  comfort: "var(--rhc-comfort)",
  boost: "var(--rhc-boost)",
  eco: "var(--rhc-eco)",
  sleep: "var(--rhc-sleep)",
  away: "var(--rhc-away)",
  off: "var(--rhc-off)",
};

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]
  );
}

function hhmm(iso, lang) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return "";
  const today = new Date();
  const time = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === today.toDateString()) return time;
  return `${d.toLocaleDateString(lang, { weekday: "short" })} ${time}`;
}

function fmtTemp(value) {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(1).replace(/\.0$/, "") : "–";
}

class RoomHeatingCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = {};
    this._editing = null; // status entity being edited
    this._signature = "";
  }

  static getConfigForm() {
    return {
      schema: [
        { name: "title", selector: { text: {} } },
        {
          name: "rooms",
          selector: {
            entity: {
              multiple: true,
              filter: { integration: DOMAIN, domain: "sensor" },
            },
          },
        },
        { name: "show_house", selector: { boolean: {} } },
        { name: "columns", selector: { number: { min: 1, max: 4, mode: "box" } } },
      ],
    };
  }

  static getStubConfig() {
    return { show_house: true };
  }

  setConfig(config) {
    this._config = { show_house: true, columns: 2, ...config };
    this._signature = "";
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    const sig = this._computeSignature();
    if (sig === this._signature) return;
    this._signature = sig;
    if (this._editing) return; // do not wipe the form while typing
    this._render();
  }

  getCardSize() {
    return 2 + 3 * this._rooms().length;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  get _t() {
    const lang = (this._hass?.language || "en").slice(0, 2);
    return TEXT[lang] || TEXT.en;
  }

  // ------------------------------------------------------------ entities
  _registry() {
    return Object.values(this._hass?.entities || {}).filter((e) => e.platform === DOMAIN);
  }

  _rooms() {
    if (!this._hass) return [];
    const wanted = this._config.rooms;
    let ids;
    if (Array.isArray(wanted) && wanted.length) {
      ids = wanted;
    } else {
      ids = this._registry()
        .filter((e) => e.translation_key === "reason" && !e.hidden)
        .map((e) => e.entity_id)
        .sort((a, b) => this._name(a).localeCompare(this._name(b)));
    }
    return ids.filter((id) => this._hass.states[id]);
  }

  _sibling(entityId, key) {
    const reg = this._hass.entities?.[entityId];
    if (!reg) return undefined;
    const found = this._registry().find(
      (e) => e.device_id === reg.device_id && e.translation_key === key
    );
    return found?.entity_id;
  }

  _house(key) {
    return this._registry().find((e) => e.translation_key === key)?.entity_id;
  }

  _name(entityId) {
    const reg = this._hass.entities?.[entityId];
    const device = reg?.device_id ? this._hass.devices?.[reg.device_id] : undefined;
    return device?.name_by_user || device?.name || entityId;
  }

  _computeSignature() {
    if (!this._hass) return "";
    const parts = [this._hass.language];
    const ids = [
      ...this._rooms(),
      this._house("heating_mode"),
      this._house("house_state"),
      this._house("outdoor_mean"),
      this._house("heat_demand"),
      this._house("dry_run"),
    ];
    for (const room of this._rooms()) {
      const climate = this._hass.states[room]?.attributes?.climate_entity;
      if (climate) ids.push(climate);
    }
    for (const id of ids) {
      const st = id && this._hass.states[id];
      if (st) parts.push(id, st.last_updated);
    }
    return parts.join("|");
  }

  _stateText(entityId) {
    const st = this._hass.states[entityId];
    if (!st) return "";
    return this._hass.formatEntityState ? this._hass.formatEntityState(st) : st.state;
  }

  // ------------------------------------------------------------- actions
  _call(domain, service, data) {
    return this._hass.callService(domain, service, data).catch((err) => {
      this._toast(err?.message || String(err));
    });
  }

  _toast(message) {
    this.dispatchEvent(
      new CustomEvent("hass-notification", { detail: { message }, bubbles: true, composed: true })
    );
  }

  _moreInfo(entityId) {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })
    );
  }

  _onClick(ev) {
    const el = ev.target.closest("[data-action]");
    if (!el) return;
    const { action, entity } = el.dataset;
    switch (action) {
      case "mode":
        this._call("select", "select_option", { entity_id: entity, option: el.dataset.option });
        break;
      case "press":
        this._call("button", "press", { entity_id: entity });
        break;
      case "more":
        this._moreInfo(entity);
        break;
      case "edit":
        this._editing = entity;
        this._render();
        break;
      case "cancel":
        this._editing = null;
        this._render();
        break;
      case "save":
        this._save(entity);
        break;
    }
  }

  async _save(statusEntity) {
    const root = this.shadowRoot;
    const weekdays = root.querySelector("#rhc-weekdays")?.value ?? "";
    const weekend = root.querySelector("#rhc-weekend")?.value ?? "";
    try {
      await this._hass.callService(DOMAIN, "set_schedule", {
        entity_id: statusEntity,
        weekdays,
        weekend,
      });
      this._editing = null;
      this._signature = "";
      this._render();
    } catch (err) {
      this._toast(err?.message || String(err));
    }
  }

  // ------------------------------------------------------------- render
  _render() {
    if (!this._hass) return;
    const t = this._t;
    const rooms = this._rooms();
    const title = this._config.title ?? t.title;
    const cols = Math.max(1, Math.min(4, Number(this._config.columns) || 2));

    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        ${this._config.show_house !== false ? this._renderHouse(title) : title ? `<div class="title">${esc(title)}</div>` : ""}
        ${
          rooms.length
            ? `<div class="rooms" style="--rhc-cols:${cols}">${rooms.map((r) => this._renderRoom(r)).join("")}</div>`
            : `<div class="empty">${esc(t.noRooms)}</div>`
        }
      </ha-card>`;
    this.shadowRoot.querySelector("ha-card").addEventListener("click", (ev) => this._onClick(ev));
  }

  _renderHouse(title) {
    const t = this._t;
    const modeId = this._house("heating_mode");
    const mode = modeId ? this._hass.states[modeId]?.state : undefined;
    const stateId = this._house("house_state");
    const outdoorId = this._house("outdoor_mean");
    const demandId = this._house("heat_demand");
    const dryId = this._house("dry_run");
    const dry = dryId && this._hass.states[dryId]?.state === "on";
    const outdoor = outdoorId ? this._hass.states[outdoorId]?.state : undefined;
    const demand = demandId ? this._hass.states[demandId]?.state : undefined;

    const modes = ["auto", "vacation", "off"]
      .map(
        (m) => `<button class="seg ${mode === m ? "on" : ""}" data-action="mode" data-entity="${esc(
          modeId
        )}" data-option="${m}">${esc(t[m])}</button>`
      )
      .join("");

    return `
      <div class="house">
        <div class="house-top">
          <div class="title">${esc(title)}</div>
          <div class="house-info">
            ${stateId ? `<span class="chip" data-action="more" data-entity="${esc(stateId)}"><ha-icon icon="mdi:home-account"></ha-icon>${esc(this._stateText(stateId))}</span>` : ""}
            ${outdoor && !isNaN(Number(outdoor)) ? `<span class="chip" data-action="more" data-entity="${esc(outdoorId)}"><ha-icon icon="mdi:thermometer"></ha-icon>${fmtTemp(outdoor)} °C</span>` : ""}
            ${demand !== undefined ? `<span class="chip" data-action="more" data-entity="${esc(demandId)}"><ha-icon icon="mdi:fire"></ha-icon>${esc(demand)} ${esc(t.demand)}</span>` : ""}
          </div>
        </div>
        ${modeId ? `<div class="segs">${modes}</div>` : ""}
        ${dry ? `<div class="dry" data-action="more" data-entity="${esc(dryId)}"><ha-icon icon="mdi:test-tube"></ha-icon>${esc(t.dry)}</div>` : ""}
      </div>`;
  }

  _renderRoom(statusId) {
    const t = this._t;
    const lang = this._hass.language || "en";
    const st = this._hass.states[statusId];
    const a = st.attributes || {};
    const name = this._name(statusId);
    const preset = a.preset || "";
    const color = PRESET_COLOR[preset] || "var(--rhc-eco)";
    const boostId = this._sibling(statusId, "boost");
    const backId = this._sibling(statusId, "back_to_auto");
    const adoptId = this._sibling(statusId, "adopt_learned");
    const climate = a.climate_entity;

    const chips = [];
    if (a.window_open) chips.push(["mdi:window-open-variant", t.window, "warn"]);
    if (a.ventilate) chips.push(["mdi:water-percent", `${t.ventilate} ${fmtTemp(a.humidity)} %`, "warn"]);
    if (a.asleep) chips.push(["mdi:sleep", t.asleep, ""]);
    else if (a.occupied) chips.push(["mdi:account", t.occupied, ""]);
    if (a.learning_mode && a.learning_mode !== "off") chips.push(["mdi:school-outline", t.learned, ""]);

    const footer = a.auto_resumes
      ? `${t.until} ${hhmm(a.auto_resumes, lang)}`
      : a.next_change
        ? `${t.next} ${hhmm(a.next_change, lang)}`
        : "";

    const editing = this._editing === statusId;
    const fixed = a.fixed_week || [];
    const suggestedTemps = a.suggested_temperatures || {};

    return `
      <div class="room" style="--rhc-accent:${color}">
        <div class="room-head">
          <div class="icon" data-action="more" data-entity="${esc(climate)}">
            <ha-icon icon="${ICONS[a.room_type] || ICONS.other}"></ha-icon>
          </div>
          <div class="room-title" data-action="more" data-entity="${esc(climate)}">
            <div class="name">${esc(name)}</div>
            <div class="status" data-action="more" data-entity="${esc(statusId)}">${esc(this._stateText(statusId))}</div>
          </div>
          <div class="temps" data-action="more" data-entity="${esc(climate)}">
            <div class="current">${fmtTemp(a.current_temperature)}<span>°C</span></div>
            <div class="target"><ha-icon icon="mdi:arrow-right-thin"></ha-icon>${fmtTemp(a.target_temperature)} °C</div>
          </div>
        </div>
        ${chips.length ? `<div class="chips">${chips.map(([i, l, c]) => `<span class="chip small ${c}"><ha-icon icon="${i}"></ha-icon>${esc(l)}</span>`).join("")}</div>` : ""}
        ${this._renderTimeline(a)}
        <div class="room-foot">
          <span class="muted">${esc(footer)}</span>
          <span class="actions">
            ${a.plan_source !== "entity" ? `<button class="btn" data-action="edit" data-entity="${esc(statusId)}" title="${esc(t.edit)}"><ha-icon icon="mdi:calendar-edit"></ha-icon></button>` : ""}
            ${backId ? `<button class="btn" data-action="press" data-entity="${esc(backId)}"><ha-icon icon="mdi:refresh-auto"></ha-icon>${esc(t.back)}</button>` : ""}
            ${boostId ? `<button class="btn accent" data-action="press" data-entity="${esc(boostId)}"><ha-icon icon="mdi:fire"></ha-icon>${esc(t.boost)}</button>` : ""}
          </span>
        </div>
        ${
          editing
            ? `<div class="editor">
                <label>${esc(t.weekdays)}<input id="rhc-weekdays" value="${esc(fixed[0] || "")}" placeholder="06:00-08:00, 16:30-22:30"></label>
                <label>${esc(t.weekend)}<input id="rhc-weekend" value="${esc(fixed[5] || "")}" placeholder="07:30-23:00"></label>
                <div class="muted small">${esc(t.hint)} · ${esc(t.suggested)}: ${["comfort", "eco", "sleep"]
                  .filter((k) => suggestedTemps[k] !== undefined)
                  .map((k) => `${t[k]} ${fmtTemp(suggestedTemps[k])} °C`)
                  .join(", ")}</div>
                ${a.learned_week && a.learning_mode === "suggest" ? `<div class="muted small">${esc(t.suggestion)}: ${esc(a.learned_week[0] || "–")} / ${esc(a.learned_week[5] || "–")}</div>` : ""}
                <div class="editor-actions">
                  ${adoptId ? `<button class="btn" data-action="press" data-entity="${esc(adoptId)}"><ha-icon icon="mdi:school"></ha-icon>${esc(t.adopt)}</button>` : ""}
                  <span class="spacer"></span>
                  <button class="btn" data-action="cancel">${esc(t.cancel)}</button>
                  <button class="btn accent" data-action="save" data-entity="${esc(statusId)}">${esc(t.save)}</button>
                </div>
              </div>`
            : ""
        }
      </div>`;
  }

  _renderTimeline(a) {
    const now = new Date();
    const minute = now.getHours() * 60 + now.getMinutes();
    const pct = (m) => `${((m / 1440) * 100).toFixed(2)}%`;
    const blocks = (a.plan_today || [])
      .map(([s, e]) => `<div class="blk" style="left:${pct(s)};width:${pct(e - s)}"></div>`)
      .join("");
    const lead = Number(a.preheat_minutes) || 0;
    const pre = lead
      ? (a.plan_today || [])
          .map(([s]) => {
            const ps = Math.max(0, s - lead);
            return s > ps ? `<div class="pre" style="left:${pct(ps)};width:${pct(s - ps)}"></div>` : "";
          })
          .join("")
      : "";
    const learned =
      a.learning_mode === "suggest"
        ? (a.learned_today || [])
            .map(([s, e]) => `<div class="lrn" style="left:${pct(s)};width:${pct(e - s)}"></div>`)
            .join("")
        : "";
    const always = a.plan_source === "always" ? `<div class="blk" style="left:0;width:100%"></div>` : "";
    return `
      <div class="timeline" title="${esc((a.plan_week || [])[(now.getDay() + 6) % 7] || "")}">
        <div class="track">${always}${pre}${blocks}${learned}<div class="now" style="left:${pct(minute)}"></div></div>
        <div class="ticks"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div>
      </div>`;
  }
}

const STYLE = `
  :host {
    --rhc-comfort: var(--state-climate-heat-color, #ff8100);
    --rhc-boost: var(--error-color, #db4437);
    --rhc-eco: var(--state-climate-auto-color, #4caf50);
    --rhc-sleep: var(--state-climate-cool-color, #2b9af9);
    --rhc-away: var(--disabled-color, #9e9e9e);
    --rhc-off: var(--disabled-color, #9e9e9e);
    --rhc-radius: var(--ha-card-border-radius, 12px);
  }
  ha-card { padding: 16px; display: flex; flex-direction: column; gap: 14px; }
  ha-icon { --mdc-icon-size: 18px; }
  .title { font-size: 1.25rem; font-weight: 500; color: var(--primary-text-color); }
  .house { display: flex; flex-direction: column; gap: 10px; }
  .house-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .house-info { display: flex; gap: 6px; flex-wrap: wrap; }
  .chip { display: inline-flex; align-items: center; gap: 4px; padding: 4px 10px; border-radius: 999px;
    background: var(--secondary-background-color); color: var(--primary-text-color); font-size: 0.85rem; cursor: pointer; }
  .chip.small { padding: 2px 8px; font-size: 0.75rem; cursor: default; }
  .chip.small ha-icon { --mdc-icon-size: 14px; }
  .chip.warn { background: color-mix(in srgb, var(--warning-color, #ffa600) 20%, transparent); }
  .segs { display: flex; background: var(--secondary-background-color); border-radius: 999px; padding: 3px; }
  .seg { flex: 1; border: 0; background: transparent; color: var(--primary-text-color); padding: 8px 6px;
    border-radius: 999px; font: inherit; font-size: 0.9rem; cursor: pointer; }
  .seg.on { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .dry { display: flex; align-items: center; gap: 6px; font-size: 0.85rem; padding: 6px 10px; border-radius: 8px;
    background: color-mix(in srgb, var(--warning-color, #ffa600) 18%, transparent); cursor: pointer; }
  .rooms { display: grid; grid-template-columns: repeat(var(--rhc-cols), minmax(0, 1fr)); gap: 12px; align-items: start; }
  @container (max-width: 520px) { .rooms { grid-template-columns: 1fr; } }
  @media (max-width: 600px) { .rooms { grid-template-columns: 1fr; } }
  .room { border-radius: var(--rhc-radius); padding: 12px; display: flex; flex-direction: column; gap: 10px;
    background: color-mix(in srgb, var(--rhc-accent) 8%, var(--card-background-color, var(--ha-card-background, #fff)));
    border: 1px solid color-mix(in srgb, var(--rhc-accent) 25%, var(--divider-color, transparent)); }
  .room-head { display: flex; align-items: center; gap: 10px; }
  .icon { width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center; flex: none; cursor: pointer;
    background: color-mix(in srgb, var(--rhc-accent) 22%, transparent); color: var(--rhc-accent); }
  .icon ha-icon { --mdc-icon-size: 22px; }
  .room-title { flex: 1; min-width: 0; cursor: pointer; }
  .name { font-weight: 500; color: var(--primary-text-color); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .status { font-size: 0.85rem; color: var(--rhc-accent); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .temps { text-align: right; cursor: pointer; }
  .current { font-size: 1.6rem; font-weight: 400; line-height: 1; color: var(--primary-text-color); }
  .current span { font-size: 0.9rem; margin-left: 2px; color: var(--secondary-text-color); }
  .target { font-size: 0.8rem; color: var(--secondary-text-color); display: flex; align-items: center; justify-content: flex-end; }
  .target ha-icon { --mdc-icon-size: 16px; }
  .chips { display: flex; gap: 6px; flex-wrap: wrap; }
  .timeline .track { position: relative; height: 10px; border-radius: 5px; background: var(--secondary-background-color); overflow: hidden; }
  .blk { position: absolute; top: 0; bottom: 0; background: var(--rhc-comfort); opacity: 0.85; }
  .pre { position: absolute; top: 0; bottom: 0; background: repeating-linear-gradient(45deg, var(--rhc-comfort) 0 3px, transparent 3px 6px); opacity: 0.6; }
  .lrn { position: absolute; top: 2px; bottom: 2px; border: 1.5px dashed var(--primary-text-color); border-radius: 3px; opacity: 0.55; }
  .now { position: absolute; top: -2px; bottom: -2px; width: 2px; background: var(--primary-text-color); }
  .ticks { display: flex; justify-content: space-between; font-size: 0.65rem; color: var(--secondary-text-color); margin-top: 2px; }
  .room-foot { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .muted { color: var(--secondary-text-color); font-size: 0.8rem; }
  .small { font-size: 0.75rem; }
  .actions { display: flex; gap: 6px; margin-left: auto; }
  .btn { display: inline-flex; align-items: center; gap: 4px; border: 0; border-radius: 999px; padding: 6px 10px;
    background: var(--secondary-background-color); color: var(--primary-text-color); font: inherit; font-size: 0.8rem; cursor: pointer; }
  .btn.accent { background: var(--rhc-accent); color: #fff; }
  .editor { display: flex; flex-direction: column; gap: 8px; border-top: 1px solid var(--divider-color); padding-top: 10px; }
  .editor label { display: flex; flex-direction: column; gap: 4px; font-size: 0.8rem; color: var(--secondary-text-color); }
  .editor input { font: inherit; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--divider-color);
    background: var(--card-background-color, #fff); color: var(--primary-text-color); }
  .editor-actions { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .spacer { flex: 1; }
  .empty { color: var(--secondary-text-color); }
`;

if (!customElements.get("room-heating-card")) {
  customElements.define("room-heating-card", RoomHeatingCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "room-heating-card",
    name: "Room Heating",
    description: "All rooms of Room Heating Schedule: status, schedule, boost and heating mode.",
    preview: true,
    documentationURL: "https://github.com/edethio/ha-room-heating-schedule",
  });
  console.info(`%c ROOM-HEATING-CARD %c ${VERSION} `, "background:#ff8100;color:#fff", "");
}
