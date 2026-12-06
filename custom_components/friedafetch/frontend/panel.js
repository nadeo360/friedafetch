/* Frieda – Überblick, Nutzung, Freigaben und Änderungsprotokoll (ohne Build-Schritt, ohne Abhängigkeiten). */

const ICON_URL = new URL("icon.svg", import.meta.url).href;

// Tool name -> [area, label (de), label (en), done (de), done (en)]
const TOOLS = {
  icloud_list_calendars: ["calendar", "Kalender auflisten", "List calendars"],
  icloud_list_events: ["calendar", "Termine abrufen", "List events"],
  icloud_get_event: ["calendar", "Termin lesen", "Read event"],
  icloud_create_event: ["calendar", "Termin anlegen", "Create event", "Termin angelegt", "Event created"],
  icloud_update_event: ["calendar", "Termin ändern", "Update event", "Termin geändert", "Event updated"],
  icloud_delete_event: ["calendar", "Termin löschen", "Delete event", "Termin gelöscht", "Event deleted"],
  icloud_find_free_time: ["calendar", "Freie Zeiten suchen", "Find free time"],
  icloud_search_contacts: ["contacts", "Kontakte suchen", "Search contacts"],
  icloud_get_contact: ["contacts", "Kontakt lesen", "Read contact"],
  icloud_create_contact: ["contacts", "Kontakt anlegen", "Create contact", "Kontakt angelegt", "Contact created"],
  icloud_update_contact: ["contacts", "Kontakt ändern", "Update contact", "Kontakt geändert", "Contact updated"],
  icloud_delete_contact: ["contacts", "Kontakt löschen", "Delete contact", "Kontakt gelöscht", "Contact deleted"],
  icloud_upcoming_birthdays: ["contacts", "Geburtstage abrufen", "Upcoming birthdays"],
  icloud_find_duplicate_contacts: ["contacts", "Doppelte Kontakte finden", "Find duplicate contacts"],
  icloud_list_mailboxes: ["mail", "Postfächer auflisten", "List mailboxes"],
  icloud_search_mail: ["mail", "Mails suchen", "Search mail"],
  icloud_get_mail: ["mail", "Mail lesen", "Read mail"],
  icloud_send_mail: ["mail", "Mail senden", "Send mail", "Mail gesendet", "Mail sent"],
  icloud_mark_mail: ["mail", "Mails markieren", "Flag mail", "Mails markiert", "Mail flagged"],
  icloud_move_mail: ["mail", "Mails verschieben", "Move mail", "Mails verschoben", "Mail moved"],
  icloud_delete_mail: ["mail", "Mails löschen", "Delete mail", "Mails gelöscht", "Mail deleted"],
  icloud_mailbox_stats: ["mail", "Postfach analysieren", "Analyse mailbox"],
  icloud_unsubscribe: ["mail", "Newsletter abbestellen", "Unsubscribe", "Newsletter abbestellt", "Unsubscribed"],
  icloud_save_attachments: ["mail", "Anhänge speichern", "Save attachments", "Anhänge gespeichert", "Attachments saved"],
  icloud_list_notes: ["notes", "Notizen auflisten", "List notes"],
  icloud_get_note: ["notes", "Notiz lesen", "Read note"],
  icloud_create_note: ["notes", "Notiz anlegen", "Create note", "Notiz angelegt", "Note created"],
  icloud_update_note: ["notes", "Notiz ändern", "Update note", "Notiz geändert", "Note updated"],
  icloud_delete_note: ["notes", "Notiz löschen", "Delete note", "Notiz gelöscht", "Note deleted"],
  icloud_approval_status: ["approvals", "Freigabestatus abfragen", "Approval status"],
  icloud_list_rules: ["rules", "Regeln auflisten", "List rules"],
  icloud_create_rule: ["rules", "Regel anlegen", "Create rule", "Regel angelegt", "Rule created"],
  icloud_update_rule: ["rules", "Regel ändern", "Update rule", "Regel geändert", "Rule updated"],
  icloud_delete_rule: ["rules", "Regel löschen", "Delete rule", "Regel gelöscht", "Rule deleted"],
  icloud_run_rules: ["rules", "Regeln anwenden", "Run rules", "Regeln angewendet", "Rules applied"],
  icloud_daily_overview: ["rules", "Tagesüberblick", "Daily overview"],
  friedafetch_mail_ai_sort: ["rules", "KI-Sortierung", "AI sorting", "Mails von KI einsortiert", "Mails sorted by AI"],
};

const AREA_ICON = {
  mail: "mdi:email-outline",
  calendar: "mdi:calendar-month-outline",
  contacts: "mdi:account-box-outline",
  notes: "mdi:note-text-outline",
  rules: "mdi:email-fast-outline",
  approvals: "mdi:shield-check-outline",
  other: "mdi:tools",
};

// Texts and styles live in their own modules; they are loaded with the same ?v= as this file so that
// a browser never combines a new panel with old texts after an update.
const VERSION_QUERY = new URL(import.meta.url).search;
const [{ I18N }, { STYLE }, W] = await Promise.all([
  import(`./i18n.js${VERSION_QUERY}`),
  import(`./styles.js${VERSION_QUERY}`),
  import(`./ui.js${VERSION_QUERY}`),
]);
// shared design library (also used by Frieda Postfach)
const { ico, esc, fmt, parseTime, fmtDateTime, fmtDate, fmtClock, fmtNum } = W;

// Widgets and the optional columns of the change log (true = shown by default).
const WIDGETS = [{ id: "overview" }, { id: "access" }, { id: "approvals" }, { id: "usage" }, { id: "activity" }];
// The areas a token can be given (reading is always allowed), in the order the panel shows them.
const SCOPES = ["mail", "send", "calendar", "contacts", "notes", "delete"];
const TABLE_COLUMNS = { audit: { time: true, who: true, area: false, res: true } };

// Adds data-label attributes to the cells of each row so the CSS can stack tables on phones.
const withLabels = (rowsHtml, labels) =>
  rowsHtml
    .split("<tr")
    .map((chunk, idx) => {
      if (idx === 0) return chunk;
      let i = 0;
      return chunk.replace(/<td(?![^>]*data-label)/g, () => `<td data-label="${esc(labels[i++] ?? "")}"`);
    })
    .join("<tr");


class FriedaPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._layout = new W.Layout("friedafetch_panel", WIDGETS, TABLE_COLUMNS);
    this._s = {
      accounts: [],
      entryId: null,
      error: null,
      overview: null,
      audit: [],
      quota: {},
      approvals: null,
      auditLimit: 500, // everything that is kept; the table pages it
      filter: { q: "", area: "", result: "", source: "" },
      busy: false,
      loaded: false,
      auditOpen: null,
    };
  }

  connectedCallback() {
    // Home Assistant may create this element and set hass/narrow/panel/route before the module has finished
    // loading (it awaits its texts and styles). Those values then sit on the element as plain properties and hide
    // the setters, so the panel would never start. Hand them to the setters now.
    for (const prop of ["panel", "narrow", "route", "hass"]) {
      if (Object.prototype.hasOwnProperty.call(this, prop)) {
        const value = this[prop];
        delete this[prop];
        this[prop] = value;
      }
    }
    this._onVisible = () => {
      if (document.visibilityState === "visible") this._autoRefresh();
    };
    document.addEventListener("visibilitychange", this._onVisible);
    this._onDocClick = (ev) => {
      const menu = this.shadowRoot.querySelector("details.menu[open]");
      if (menu && !ev.composedPath().includes(menu)) menu.removeAttribute("open");
    };
    document.addEventListener("click", this._onDocClick);
    // live updates arrive through the subscription; the slow timer keeps relative times fresh and is the fallback
    this._timer = setInterval(() => this._autoRefresh(), 60000);
    this._onKey = (ev) => this._shortcut(ev);
    this.addEventListener("keydown", this._onKey);
    this._subscribe();
  }

  // Keyboard (nothing typed into a field): 1–3 the tabs, / the search of the change log, ? every key.
  // A key the panel handled does not also reach Home Assistant's own shortcuts.
  _shortcut(ev) {
    if (ev.ctrlKey || ev.metaKey || ev.altKey || this._s.confirm) return;
    if (this._s.keys) {
      if (ev.key === "Escape" || ev.key === "?") this._keysClose();
      return;
    }
    if (ev.composedPath()[0]?.closest?.("input, select, textarea, [contenteditable]")) return;
    const tabs = this._s.loaded && this._s.entryId ? this._tabs() : [];
    let done = false;
    if (ev.key === "?") {
      this._s.keys = true;
      this._render();
      this.shadowRoot.querySelector('.keys [data-action="keys-close"]')?.focus({ preventScroll: true });
      done = true;
    } else if (/^[1-9]$/.test(ev.key) && tabs[Number(ev.key) - 1]) {
      this._goTab(tabs[Number(ev.key) - 1].id);
      this.shadowRoot.querySelector(`#tab-${tabs[Number(ev.key) - 1].id}`)?.focus({ preventScroll: true });
      done = true;
    } else if (ev.key === "/") {
      if (this._tab(tabs) !== "activity") this._goTab("activity");
      const q = this.shadowRoot.querySelector('input[data-filter="q"]');
      if (q) {
        q.focus();
        q.select();
        done = true;
      }
    }
    if (done) {
      ev.preventDefault();
      ev.stopPropagation();
    }
  }

  _goTab(id) {
    if (this._tab(this._tabs()) !== id) this._enter = true;
    this._layout.setOpt("tabs", "current", id);
    this._layout.editing = false;
    this._render();
  }

  _keysClose() {
    this._s.keys = false;
    this._render();
  }

  _renderKeys() {
    if (!this._s.keys) return "";
    const t = this.t;
    return `<div class="modal-backdrop" data-action="keys-close"></div>
      <div class="modal neutral keys" role="dialog" aria-modal="true" aria-labelledby="keys-title">
        <div class="modal-head"><span class="modal-icon">${ico("keyboard-outline")}</span><h3 id="keys-title">${esc(t.keysTitle)}</h3></div>
        <dl class="keylist">${t.keysList.map(([k, v]) => `<div><dt><kbd>${esc(k)}</kbd></dt><dd>${esc(v)}</dd></div>`).join("")}</dl>
        <div class="modal-actions"><button data-action="keys-close">${esc(t.keysClose)}</button></div>
      </div>`;
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    clearTimeout(this._liveTimer);
    document.removeEventListener("visibilitychange", this._onVisible);
    document.removeEventListener("click", this._onDocClick);
    this.removeEventListener("keydown", this._onKey);
    this._unsubscribe();
  }

  // A redraw now would get in the way: the user is choosing, typing, deciding or has a menu open.
  _canRefresh() {
    const s = this._s;
    if (!this._hass || !s.loaded || !s.entryId || s.busy || s.confirm || document.visibilityState !== "visible") return false;
    const active = this.shadowRoot.activeElement;
    if (active && ["SELECT", "INPUT", "TEXTAREA"].includes(active.tagName)) return false;
    return !this.shadowRoot.querySelector("details[open]");
  }

  // ------------------------------------------------------------ live updates
  async _subscribe() {
    if (this._unsub || this._subscribing || !this._hass?.connection || !this.isConnected) return;
    this._subscribing = true;
    try {
      this._unsub = await this._hass.connection.subscribeMessage((ev) => this._onLive(ev), { type: "friedafetch/subscribe" });
      if (!this.isConnected) this._unsubscribe();
    } catch (err) {
      this._unsub = null; // an older Frieda without live updates: the timer keeps the panel current
    }
    this._subscribing = false;
  }

  _unsubscribe() {
    const unsub = this._unsub;
    this._unsub = null;
    if (unsub) Promise.resolve(unsub()).catch(() => {});
  }

  // Collects the changed parts for a moment, then reloads only those.
  _onLive(ev) {
    if (!ev || (ev.entry_id && ev.entry_id !== this._s.entryId)) {
      if (ev?.topic === "approvals") (this._live ||= new Set()).add("accounts"); // badge of another account
      else return;
    } else (this._live ||= new Set()).add(ev.topic);
    clearTimeout(this._liveTimer);
    this._liveTimer = setTimeout(() => this._flushLive(), 400);
  }

  async _flushLive() {
    if (!this._live?.size) return;
    if (!this._canRefresh()) {
      this._liveTimer = setTimeout(() => this._flushLive(), 1500); // try again once the user is done
      return;
    }
    const topics = this._live;
    this._live = new Set();
    const jobs = [];
    if (topics.has("audit")) jobs.push(this._loadAudit(true));
    if (topics.has("approvals")) jobs.push(this._loadApprovals());
    if (topics.has("approvals") || topics.has("accounts")) jobs.push(this._loadAccounts());
    if (topics.has("usage") || topics.has("overview")) jobs.push(this._loadOverview());
    await Promise.all(jobs.map((j) => j.catch(() => null)));
    this._render();
    this._fresh = null; // the highlight plays once
  }

  async _autoRefresh() {
    if (!this._canRefresh()) return;
    try {
      await this._reload();
      this._render();
    } catch (err) {
      /* keep the last state on transient errors */
    }
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._init();
    if (first) this._subscribe();
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = hass;
      menu.narrow = this._narrow;
    }
  }
  set narrow(v) {
    this._narrow = v;
  }
  set panel(p) {
    this._panel = p;
  }

  get lang() {
    const lang = (this._hass?.locale?.language || this._hass?.language || "en").toLowerCase();
    return lang.startsWith("de") ? "de" : "en";
  }

  get t() {
    return I18N[this.lang];
  }

  _toolLabel(name, done = false) {
    const info = TOOLS[name];
    if (!info) return name;
    const de = this.lang === "de";
    if (done && info[3]) return de ? info[3] : info[4];
    return de ? info[1] : info[2];
  }

  _area(name) {
    return TOOLS[name]?.[0] || "other";
  }

  _rel(iso) {
    const t = this.t;
    const d = parseTime(iso);
    if (!d || isNaN(d)) return "–";
    const min = Math.round((Date.now() - d.getTime()) / 60000);
    if (min < 1) return t.justNow;
    if (min < 60) return fmt(t.minAgo, min);
    if (min < 24 * 60) return fmt(t.hAgo, Math.floor(min / 60));
    const days = Math.floor(min / 1440);
    if (days < 2) return t.yesterday.toLowerCase();
    if (days < 7) return fmt(t.dAgo, days);
    return fmtDate(iso);
  }

  _source(src) {
    const t = this.t;
    if (!src || src === "unknown") return t.srcUnknown;
    if (src === "friedafetch") return t.srcEndpoint;
    if (src === "mcp_server") return t.srcHaMcp;
    return fmt(t.srcAssist, src);
  }

  async _ws(msg) {
    return this._hass.callWS(msg);
  }

  async _init() {
    this._render();
    try {
      await Promise.all([this._loadAccounts(), this._layout.load(this._hass)]);
      if (this._s.entryId) await this._reload();
    } catch (err) {
      this._s.error = err.message || String(err);
    }
    this._s.loaded = true;
    this._render();
  }

  async _reload() {
    await this._loadAccounts();
    const jobs = [this._loadOverview(), this._loadAudit(), this._loadApprovals(), this._loadAccess()];
    await Promise.all(jobs.map((j) => j.catch(() => null)));
  }

  async _call(fn) {
    this._s.busy = true;
    this._s.error = null;
    this._render();
    try {
      await fn();
    } catch (err) {
      this._s.error = err.message || String(err);
    }
    this._s.busy = false;
    this._render();
  }

  async _loadAccounts() {
    const { accounts, version } = await this._ws({ type: "friedafetch/accounts" });
    this._s.accounts = accounts;
    this._s.serverVersion = version || null;
    if (!accounts.some((a) => a.entry_id === this._s.entryId)) this._s.entryId = accounts[0]?.entry_id || null;
  }

  async _loadOverview() {
    this._s.overview = await this._ws({ type: "friedafetch/overview", entry_id: this._s.entryId });
  }

  async _loadAccess() {
    this._s.access = await this._ws({ type: "friedafetch/access/list" });
  }

  // A switch changed: the token's areas are what its switches show (all on: no limit, as for an unknown token).
  // Switches stay usable while saving (a disabled one would lose the keyboard focus): changes go out one by one.
  _accessQueue(fn) {
    this._accessChain = (this._accessChain || Promise.resolve()).then(() => this._call(fn));
    return this._accessChain;
  }

  async _setScopes(tokenId) {
    const boxes = [...this.shadowRoot.querySelectorAll(`input[data-scope][data-token="${CSS.escape(tokenId)}"]`)];
    const on = boxes.filter((b) => b.checked).map((b) => b.dataset.scope);
    const scopes = on.length === SCOPES.length ? null : on;
    await this._accessQueue(async () => {
      const res = await this._ws({ type: "friedafetch/access/set", token_id: tokenId, scopes });
      this._s.access = { ...this._s.access, ...res };
    });
  }

  async _setNewReadOnly(value) {
    await this._accessQueue(async () => {
      const res = await this._ws({ type: "friedafetch/access/set", new_read_only: value });
      this._s.access = { ...this._s.access, ...res };
    });
  }

  async _forgetToken(tokenId) {
    await this._call(async () => {
      const res = await this._ws({ type: "friedafetch/access/forget", token_id: tokenId });
      this._s.access = { ...this._s.access, ...res };
    });
  }

  // Rights per access token: what each Home Assistant token may do on the endpoint.
  _renderAccess() {
    const t = this.t;
    const acc = this._s.access;
    if (!acc) return "";
    const counts = acc.scopes || {};
    const off = this._s.busy ? "disabled" : "";
    const rows = (acc.tokens || [])
      .map((tk) => {
        const id = esc(tk.id);
        const fresh = parseTime(tk.last_seen) && Date.now() - parseTime(tk.last_seen).getTime() < 24 * 3600 * 1000;
        const who = [tk.user, tk.client].filter(Boolean).join(" · ");
        const name = tk.exists ? tk.name || t.accTokenNoName : t.accTokenGone;
        const switches = SCOPES.map((sc) => {
          const n = counts[sc] ?? 0;
          return `<label class="accsw"><input type="checkbox" class="switch" data-scope="${sc}" data-token="${id}" ${tk.scopes.includes(sc) ? "checked" : ""}><span>${esc(t.scope[sc])}</span><span class="muted n">${esc(fmtNum(n))}</span></label>`;
        }).join("");
        const state = tk.limited ? (tk.scopes.length === 1 ? t.accReadOnly : t.accLimited) : t.accAll;
        return `<li class="acc ${tk.exists ? "" : "gone"}">
          <div class="acc-head"><span class="dot ${fresh ? "" : "off"}"></span><strong class="nm">${esc(name)}</strong><span class="badge ${tk.limited ? "" : "warn"}">${esc(state)}</span><span class="muted seen">${esc(tk.last_seen ? fmt(t.clientSeen, this._rel(tk.last_seen)) : "")}</span></div>
          ${who ? `<div class="muted acc-who">${esc(who)}</div>` : ""}
          ${tk.exists ? `<div class="acc-scopes" role="group" aria-label="${esc(fmt(t.accScopesOf, name))}"><span class="accsw fixed"><ha-icon icon="mdi:check"></ha-icon><span>${esc(t.scope.read)}</span></span>${switches}</div>` : `<div class="line"><span class="muted">${esc(t.accGoneHint)}</span><button class="link small" data-action="access-forget" data-token="${id}" ${off}>${esc(t.accForget)}</button></div>`}
        </li>`;
      })
      .join("");
    return `<div class="card access"><div class="chead"><h2>${esc(t.accTitle)}</h2></div>
      <p class="muted">${esc(t.accIntro)}</p>
      <label class="accsw newro"><input type="checkbox" class="switch" id="acc-new-ro" ${acc.new_read_only ? "checked" : ""}><span>${esc(t.accNewReadOnly)}</span></label>
      ${rows ? `<ul class="acclist">${rows}</ul>` : `<p class="muted">${esc(t.accNone)}</p>`}
    </div>`;
  }

  async _loadApprovals() {
    this._s.approvals = await this._ws({ type: "friedafetch/approvals/list", entry_id: this._s.entryId });
  }

  // live: entries that were not there before are highlighted briefly
  async _loadAudit(live = false) {
    const res = await this._ws({ type: "friedafetch/audit/list", entry_id: this._s.entryId, limit: this._s.auditLimit });
    const known = new Set((this._s.audit || []).map((e) => e.id));
    this._s.audit = res.entries || [];
    if (live && known.size) this._fresh = new Set(this._s.audit.filter((e) => !known.has(e.id)).map((e) => e.id));
    this._s.quota = res.quota || {};
  }

  // Approving can take a few seconds (the mail is sent right away): the row shows the progress until the result is in.
  async _decide(requestId, decision) {
    const t = this.t;
    if (this._s.deciding) return;
    this._s.deciding = { id: requestId, decision };
    this._s.error = null;
    this._render();
    try {
      const res = await this._ws({ type: "friedafetch/approvals/decide", entry_id: this._s.entryId, request_id: requestId, decision });
      const req = res?.request || {};
      const sent = req.tool === "icloud_send_mail";
      const message = {
        executed: sent ? t.toastSent : t.toastDone,
        failed: fmt(t.toastFailed, req.error || ""),
        denied: t.toastDenied,
        cancelled: t.toastCancelled,
      }[req.status];
      if (message) W.toast(this, message);
    } catch (err) {
      this._s.error = err.message || String(err);
    }
    this._s.deciding = null;
    await this._reload().catch(() => null);
    this._render();
  }

  async _clearAudit() {
    const t = this.t;
    if (!(await this._confirm({ title: t.confirmClearTitle, text: t.confirmClear, ok: t.clearOk }))) return;
    await this._call(async () => {
      await this._ws({ type: "friedafetch/audit/clear", entry_id: this._s.entryId });
      await this._loadAudit();
    });
  }

  async _resetUsage() {
    const t = this.t;
    if (!(await this._confirm({ title: t.confirmResetUsageTitle, text: t.confirmResetUsage, ok: t.resetOk }))) return;
    await this._call(async () => {
      await this._ws({ type: "friedafetch/usage/reset", entry_id: this._s.entryId });
      await this._loadOverview();
    });
  }

  // Confirmation in the panel's own design (window.confirm looks foreign and is not shown by every app).
  _confirm({ title, text, ok, irreversible = true }) {
    if (this._confirmResolve) this._confirmResolve(false);
    return new Promise((resolve) => {
      this._confirmResolve = resolve;
      this._s.confirm = { title, text, ok, irreversible };
      this._render();
      this.shadowRoot.querySelector('.modal [data-action="confirm-no"]')?.focus({ preventScroll: true });
    });
  }

  _confirmDone(value) {
    const resolve = this._confirmResolve;
    this._confirmResolve = null;
    this._s.confirm = null;
    this._render();
    if (resolve) resolve(value);
  }

  // After an update Home Assistant keeps the old code of an open panel until it is reloaded.
  _renderUpdateHint() {
    const loaded = new URLSearchParams(VERSION_QUERY).get("v");
    const server = this._s.serverVersion;
    if (!loaded || !server || loaded === server) return "";
    const t = this.t;
    return `<div class="info update-hint" data-announce>${ico("update")}<span class="grow">${esc(t.updateReady)}</span><button class="small" data-action="reload">${esc(t.reloadNow)}</button></div>`;
  }

  _renderConfirm() {
    return W.renderConfirm(this._s.confirm, this.t);
  }

  async _switchAccount(entryId) {
    this._s.entryId = entryId;
    await this._call(() => this._reload());
  }

  // Copies an address: Home Assistant's toast confirms it; if the browser refuses, the address is selected instead.
  async _copy(text, btn) {
    if (await W.copyText(text, btn)) {
      W.toast(this, this.t.copiedToast);
      const old = btn.textContent;
      btn.textContent = this.t.copied;
      setTimeout(() => (btn.textContent = old), 1500);
      return;
    }
    const code = btn.parentElement?.querySelector("code");
    if (code) {
      const range = document.createRange();
      range.selectNodeContents(code);
      window.getSelection()?.removeAllRanges();
      window.getSelection()?.addRange(range);
    }
    W.toast(this, this.t.copyFailed);
  }

  _account() {
    return this._s.accounts.find((a) => a.entry_id === this._s.entryId) || null;
  }

  // ------------------------------------------------------------ accounts
  _renderAccounts() {
    const t = this.t;
    const s = this._s;
    if (s.accounts.length < 2) return "";
    const tabs = s.accounts
      .map((a) => {
        const active = a.entry_id === s.entryId;
        const badges = [
          a.read_only ? `<span class="badge warn">${esc(t.accountReadOnly)}</span>` : "",
          a.mail_enabled ? "" : `<span class="badge warn">${esc(t.accountNoMail)}</span>`,
          a.mail_enabled && !a.read_only && !a.allow_send ? `<span class="badge">${esc(t.accountNoSend)}</span>` : "",
          !a.read_only && !a.allow_delete ? `<span class="badge">${esc(t.accountNoDelete)}</span>` : "",
          a.approvals_pending ? `<span class="badge warn">${esc(t.approvals)}: ${a.approvals_pending}</span>` : "",
        ].join("");
        return `<button class="tab ${active ? "active" : ""}" data-action="account" data-id="${esc(a.entry_id)}" aria-pressed="${active}">
          <span class="label"><span class="dot ${a.read_only ? "off" : ""}"></span>${esc(a.label)}</span>
          <span class="meta">${esc(a.apple_id || a.title)}</span>
          <span class="badges">${badges}</span>
        </button>`;
      })
      .join("");
    return `<div class="card"><div class="chead"><h2>${esc(t.accounts)}</h2><span class="muted">${s.accounts.length}</span></div>
      <div class="tabs">${tabs}</div>
      <p class="muted" style="margin:10px 0 0">${esc(t.switchHint)}</p></div>`;
  }

  // ------------------------------------------------------------ overview
  _renderOverview() {
    const t = this.t;
    const o = this._s.overview;
    const a = this._account();
    if (!o || !a) return "";
    const ep = o.endpoint || {};
    const origin = window.location.origin;
    // addresses of this Home Assistant: local, external, Home Assistant Cloud (and the one in use, if different)
    const bases = [...(ep.base_urls || [])];
    if (!bases.some((b) => b.url === origin)) bases.unshift({ kind: "current", url: origin });
    const base = bases.find((b) => b.url === this._s.baseUrl) || bases.find((b) => b.url === origin) || bases[0];
    const baseIcon = { local: "lan", external: "web", cloud: "cloud-outline", current: "monitor" };
    const baseLabel = { local: t.baseLocal, external: t.baseExternal, cloud: t.baseCloud, current: t.baseCurrent };
    const basePicker =
      bases.length > 1
        ? `<div class="segs bases" role="group" aria-label="${esc(t.baseGroup)}">${bases
            .map(
              (b) =>
                `<button class="seg ${b === base ? "on" : ""}" data-action="base" data-v="${esc(b.url)}" aria-pressed="${b === base}">${ico(baseIcon[b.kind] || "web")}${esc(baseLabel[b.kind] || b.kind)}</button>`
            )
            .join("")}</div>${base.kind === "external" || base.kind === "cloud" ? `<div class="line muted">${esc(t.basePublicHint)}</div>` : ""}`
        : "";
    const url = (path) => base.url + path;
    const last = o.usage?.last;
    const accountBadges = [
      a.read_only ? `<span class="badge warn">${esc(t.accountReadOnly)}</span>` : "",
      a.mail_enabled ? "" : `<span class="badge warn">${esc(t.accountNoMail)}</span>`,
      a.mail_enabled && !a.read_only && !a.allow_send ? `<span class="badge">${esc(t.accountNoSend)}</span>` : "",
      !a.read_only && !a.allow_delete ? `<span class="badge">${esc(t.accountNoDelete)}</span>` : "",
    ].join("");
    const endpointTile = `<div class="tile">
        <div class="head"><span class="dot ${ep.active ? "" : "off"}"></span><ha-icon icon="mdi:connection"></ha-icon><span>${esc(t.endpoint)}</span><span class="state">${esc(ep.active ? t.endpointOn : t.endpointOff)}</span></div>
        ${basePicker}
        <div class="url"><span class="lbl">${esc(t.endpointFull)}</span><code>${esc(url(ep.path))}</code><button class="link small" data-action="copy" data-text="${esc(url(ep.path))}">${esc(t.copy)}</button></div>
        <div class="url"><span class="lbl">${esc(t.endpointRo)}</span><code>${esc(url(ep.readonly_path))}</code><button class="link small" data-action="copy" data-text="${esc(url(ep.readonly_path))}">${esc(t.copy)}</button></div>
        <div class="line muted">${esc(fmt(t.toolsCount, ep.tools, ep.tools_readonly, ep.tools_write))} · ${esc(ep.admin_only ? t.adminOnly : t.anyToken)}</div>
        ${accountBadges ? `<div class="badges">${accountBadges}</div>` : ""}
        <div class="line"><span class="muted">${esc(t.lastRequest)}:</span>${
          last ? `<span>${esc(this._rel(last.time))} · ${esc(this._toolLabel(last.tool))}</span><span class="muted">(${esc(this._source(last.source))})</span>` : `<span class="muted">${esc(t.noRequest)}</span>`
        }</div>
      </div>`;
    const clients = (o.clients || []).slice(0, 5);
    const ha = o.ha_mcp_server || {};
    const clientsTile = `<div class="tile">
        <div class="head"><ha-icon icon="mdi:robot-outline"></ha-icon><span>${esc(t.clientsTitle)}</span></div>
        ${
          clients.length
            ? `<div class="clients">${clients
                .map((c) => {
                  const fresh = parseTime(c.last_seen) && Date.now() - parseTime(c.last_seen).getTime() < 24 * 3600 * 1000;
                  return `<div class="client"><span class="dot ${fresh ? "" : "off"}"></span><span class="name">${esc(c.name)}</span>${c.version ? `<span class="muted">${esc(c.version)}</span>` : ""}${c.profile === "readonly" ? `<span class="badge">${esc(t.profileRo)}</span>` : ""}<span class="muted seen">${esc(fmt(t.clientSeen, this._rel(c.last_seen)))}</span></div>`;
                })
                .join("")}</div>`
            : `<div class="muted">${esc(t.noClients)}</div>`
        }
        ${(o.llm_api || []).length ? `<div class="line muted">${esc(fmt(t.assistApi, o.llm_api.join(", ")))}</div>` : ""}
        ${(o.injection_locks || [])
          .map((l) => {
            const [platform, user] = String(l.source).split(":");
            const who = this._source(platform);
            return `<div class="line"><span class="dot warn"></span><span>${esc(fmt(t.injectionLock, who, fmtClock(l.until), this._toolLabel(l.tool)))}</span></div>`;
          })
          .join("")}
        ${ha.installed ? `<div class="line"><span class="dot ${ha.selected ? "" : "off"}"></span><span class="muted">${esc(ha.selected ? t.haMcpOn : t.haMcpOff)}</span></div>` : ""}
      </div>`;
    return `<div class="card"><div class="chead"><h2>${esc(t.overview)}</h2><span class="muted">${esc(a.apple_id || a.title)}</span></div>
      <div class="tiles">${endpointTile}${clientsTile}${this._renderPostfachTile(o.postfach || {})}</div></div>`;
  }

  _renderPostfachTile(pf) {
    const t = this.t;
    const st = pf.status || {};
    const dotCls = { running: "", not_loaded: "err", not_linked: "warn", not_installed: "off" }[pf.state] ?? "off";
    const stateText = { running: t.pfRunning, not_loaded: t.pfNotLoaded, not_linked: t.pfNotLinked, not_installed: t.pfNotInstalled }[pf.state] || pf.state;
    let lines = "";
    if (pf.state === "running") {
      const interval = st.interval;
      let mode = "";
      if (!st.auto) mode = t.pfModeOff;
      else if (st.push === "listening" || st.push === "connecting") mode = fmt(t.pfModePush, interval);
      else if (st.push) mode = fmt(t.pfModePushDown, interval);
      else mode = fmt(t.pfModeTimer, interval);
      lines = [
        st.rules_total !== undefined ? `<div class="line">${esc(fmt(t.pfRules, st.rules_total, st.rules_enabled))}</div>` : "",
        st.auto !== undefined ? `<div class="line muted">${esc(mode)}</div>` : "",
        `<div><a class="btn" href="/frieda-postfach">${esc(t.pfOpen)}</a></div>`,
      ].join("");
    } else {
      const hint = { not_loaded: t.pfNotLoadedHint, not_linked: t.pfNotLinkedHint, not_installed: t.pfNotInstalledHint }[pf.state];
      lines = hint ? `<div class="muted">${esc(hint)}</div>` : "";
    }
    return `<div class="tile">
      <div class="head"><span class="dot ${dotCls}"></span><ha-icon icon="mdi:email-fast-outline"></ha-icon><span>${esc(t.postfach)}</span><span class="state">${esc(stateText)}${pf.version && pf.state !== "not_installed" ? ` · v${esc(pf.version)}` : ""}</span></div>
      ${lines}
    </div>`;
  }

  // ---------------------------------------------------------------- usage
  _renderUsage() {
    const t = this.t;
    const u = this._s.overview?.usage;
    if (!u) return "";
    const q = this._s.quota || {};
    const quota = [
      ["mail_modify", t.quotaMailModify],
      ["mail_send", t.quotaMailSend],
      ["item_delete", t.quotaItemDelete],
    ]
      .map(([key, label]) => {
        const v = q[key];
        if (!v) return "";
        const warn = v.limit && v.used >= v.limit * 0.8;
        return `<span class="badge ${warn ? "warn" : ""}">${esc(label)}: ${esc(v.used)} / ${esc(v.limit || t.unlimited)}</span>`;
      })
      .join("");
    const stat = (label, b, sub) => `<div class="stat"><div class="k">${esc(label)}</div><div class="v">${esc(fmtNum(b.read + b.write))}</div>
        <div class="s">${esc(fmtNum(b.read))} ${esc(t.reads)} · ${esc(fmtNum(b.write))} ${esc(t.writes)}${b.error ? ` · ${esc(fmtNum(b.error))} ${esc(t.errors)}` : ""}</div>${sub ? `<div class="s">${esc(sub)}</div>` : ""}</div>`;
    const total = u.total.read + u.total.write;
    const header = `<div class="chead"><h2>${esc(t.usage)}</h2>${W.cardMenu([total && { action: "usage-reset", icon: "restart", label: t.resetUsage, danger: true, disabled: this._s.busy }], t)}</div>
      <p class="muted" style="margin:0 0 12px">${esc(t.usageHint)}</p>`;
    const quotaHtml = quota ? `<div class="badges" style="margin-top:12px"><span class="muted">${esc(t.quota)}:</span>${quota}</div>` : "";
    if (!total) return `<div class="card">${header}<p class="muted">${esc(t.noUsage)}</p>${quotaHtml}</div>`;
    const max = Math.max(1, ...u.series.map((d) => d.read + d.write));
    const chart = u.series
      .map((d) => {
        const r = (d.read / max) * 100;
        const w = (d.write / max) * 100;
        const tip = `${fmtDate(d.date)}: ${d.read} ${t.reads}, ${d.write} ${t.writes}${d.error ? `, ${d.error} ${t.errors}` : ""}`;
        return `<div class="col ${d.write ? "" : "solo"}" role="img" aria-label="${esc(tip)}" title="${esc(tip)}"><div class="r" style="height:${r}%"></div><div class="w" style="height:${w}%"></div></div>`;
      })
      .join("");
    const axis = u.series
      .map((d, i) => `<span>${i % 2 === u.series.length % 2 ? "" : esc(String(parseTime(d.date + "T12:00:00")?.getDate() ?? ""))}</span>`)
      .join("");
    const topMax = Math.max(1, ...u.tools.map((x) => x.count));
    const tools = u.tools
      .map((x) => {
        const ro = !TOOLS[x.tool] || !TOOLS[x.tool][3];
        return `<div class="bar"><span>${esc(this._toolLabel(x.tool))}</span><span class="muted">${esc(fmtNum(x.count))}</span>
          <div class="track"><div class="fill ${ro ? "ro" : ""}" style="width:${(x.count / topMax) * 100}%"></div></div></div>`;
      })
      .join("");
    const sources = Object.entries(u.sources || {})
      .sort((a, b) => b[1] - a[1])
      .map(([src, n]) => `<span class="chip">${esc(this._source(src))} · ${esc(fmtNum(n))}</span>`)
      .join("");
    return `<div class="card">${header}
      <div class="stats">${stat(t.today, u.today)}${stat(t.week, u.week)}${stat(t.month, u.month)}${stat(t.total, u.total, u.since ? fmt(t.since, fmtDate(u.since)) : "")}</div>
      <div class="usage-grid" style="margin-top:14px">
        <div><h3>${esc(t.last14)}</h3><div class="chart">${chart}</div><div class="axis">${axis}</div>
          <div class="legend"><span><i style="background:color-mix(in srgb, var(--primary-color) 35%, transparent)"></i>${esc(t.reads)}</span><span><i style="background:var(--primary-color)"></i>${esc(t.writes)}</span></div></div>
        <div><h3>${esc(t.topTools)}</h3><div class="bars">${tools}</div>
          ${sources ? `<h3>${esc(t.sources)}</h3><div>${sources}</div>` : ""}</div>
      </div>
      ${quotaHtml}
    </div>`;
  }

  // ------------------------------------------------------------ approvals
  // Approve/deny buttons, or the progress while a decision is being carried out.
  _decideButtons(r) {
    const t = this.t;
    const d = this._s.deciding;
    if (d && d.id === r.id) {
      const sent = r.tool === "icloud_send_mail";
      const label = d.decision === "approve" ? (sent ? t.sending : t.executing) : r.reason === "delay" ? t.cancelling : t.denying;
      return `<span class="working" role="status"><span class="spinner" aria-hidden="true"></span>${esc(label)}</span>`;
    }
    const off = this._s.busy || d ? "disabled" : "";
    return `<button data-action="approve" data-id="${esc(r.id)}" ${off}>${esc(r.reason === "delay" ? t.sendNow : t.approve)}</button> <button class="danger" data-action="deny" data-id="${esc(r.id)}" ${off}>${esc(r.reason === "delay" ? t.cancelSend : t.deny)}</button>`;
  }

  _renderApprovals() {
    const t = this.t;
    const a = this._s.approvals;
    if (!a) return "";
    const pending = (a.requests || []).filter((r) => r.status === "pending");
    const decided = (a.requests || []).filter((r) => r.status !== "pending").slice(0, 10);
    if (!a.enabled && !decided.length) return "";
    const status = (st) => `<span class="badge ${st === "pending" ? "warn" : ""}">${esc(t[st] || st)}</span>`;
    const reason = (r) => esc(t[`reason_${r}`] || r);
    const row = (r, withButtons) => `<tr>
        <td style="white-space:nowrap">${esc(fmtDateTime(r.created))}</td>
        <td>${esc(r.client ? this._source(r.client) : "–")}</td>
        <td>${esc(this._toolLabel(r.tool))}<div class="muted">${reason(r.reason)}</div></td>
        <td>${esc(r.summary)}${r.error ? `<div class="muted">${esc(r.error)}</div>` : ""}</td>
        <td>${status(r.status)}${withButtons ? `<div class="muted">${esc(r.reason === "delay" ? t.sendsAt : t.validUntil)} ${esc(fmtClock(r.expires))}</div>` : r.decided_by ? `<div class="muted">${esc(t.decidedBy)} ${esc(r.decided_by === "delay" ? t.decidedByDelay : r.decided_by === "restart" ? t.decidedByRestart : r.decided_by)}</div>` : ""}</td>
        <td class="actions" style="white-space:nowrap">${withButtons ? this._decideButtons(r) : ""}</td>
      </tr>`;
    const labels = [t.colTime, t.colWho, t.colTool, t.colDetails, t.colResult, ""];
    const table = (rows) => `<div class="scroll"><table class="stack"><thead><tr>${labels.map((l) => `<th>${esc(l)}</th>`).join("")}</tr></thead><tbody>${withLabels(rows, labels)}</tbody></table></div>`;
    return `<div class="card">
      <div class="chead"><h2>${esc(t.approvals)}${pending.length ? ` <span class="badge warn">${pending.length}</span>` : ""}</h2></div>
      <p class="muted" style="margin:0 0 10px">${esc(a.enabled ? t.approvalsHint : t.approvalsOff)}</p>
      ${a.enabled ? (pending.length ? table(pending.map((r) => row(r, true)).join("")) : `<p class="muted">${esc(t.noApprovals)}</p>`) : ""}
      ${decided.length ? `<h3>${esc(t.recentDecisions)}</h3>${table(decided.map((r) => row(r, false)).join(""))}` : ""}
    </div>`;
  }

  // ------------------------------------------------------------- activity
  _isRuleEntry(e) {
    return e.tool === "icloud_run_rules" && (String(e.client || "").startsWith("rules") || e.details?.trigger || e.params?.trigger);
  }

  _who(e) {
    const t = this.t;
    if (this._isRuleEntry(e)) {
      const trig = e.details?.trigger || e.params?.trigger || (e.client === "rules (auto)" ? "auto" : e.client === "rules (push)" ? "push" : "manual");
      const trigText = trig === "auto" ? t.triggerAuto : trig === "push" ? t.triggerPush : trig === "assistant" ? t.triggerAssistant : t.triggerManual;
      return { key: "rules", text: [`${t.srcRules} (${trigText})`, e.user].filter(Boolean).join(" · ") };
    }
    if (e.tool === "friedafetch_mail_ai_sort") {
      const trig = e.details?.trigger || e.params?.trigger;
      const trigText = trig === "auto" ? t.triggerAuto : trig === "push" ? t.triggerPush : trig === "assistant" ? t.triggerAssistant : t.triggerManual;
      return { key: "ai", text: `${t.srcAi} (${trigText})` };
    }
    const src = e.client || "unknown";
    return { key: src, text: [this._source(src), e.user].filter(Boolean).join(" · ") };
  }

  _chips(e) {
    const t = this.t;
    const d = e.details || {};
    const p = e.params || {};
    const chips = [];
    const quote = (v) => `„${v}“`;
    const n = d.count ?? (p.uids ? [].concat(p.uids).length : p.uid !== undefined && e.tool.includes("mail") ? 1 : null);
    if (e.tool.includes("_mail") && n) chips.push(n === 1 ? t.oneMail : fmt(t.nMails, n));
    else if (d.count) chips.push(`${d.count}×`);
    if (p.subject) chips.push(quote(p.subject));
    if (p.to) chips.push(`→ ${[].concat(p.to).join(", ")}`);
    if (p.target_mailbox) chips.push(`→ ${p.target_mailbox}`);
    if (p.summary || d.summary) chips.push(quote(p.summary || d.summary));
    if (p.full_name || p.name || d.name) chips.push(quote(p.full_name || p.name || d.name));
    if (p.title) chips.push(quote(p.title));
    if (p.seen === true) chips.push(this.lang === "de" ? "gelesen" : "read");
    if (p.seen === false) chips.push(this.lang === "de" ? "ungelesen" : "unread");
    if (p.flagged === true) chips.push(this.lang === "de" ? "markiert" : "flagged");
    if (p.flagged === false) chips.push(this.lang === "de" ? "Markierung entfernt" : "unflagged");
    if (d.matched !== undefined)
      chips.push(fmt(e.tool === "friedafetch_mail_ai_sort" ? t.ratedApplied : t.checkedMatched, d.checked ?? 0, d.matched));
    return chips;
  }

  _dayLabel(iso) {
    const t = this.t;
    const d = parseTime(iso);
    if (!d || isNaN(d)) return "–";
    const today = new Date();
    const y = new Date(today);
    y.setDate(today.getDate() - 1);
    if (d.toDateString() === today.toDateString()) return t.todayLabel;
    if (d.toDateString() === y.toDateString()) return t.yesterday;
    return d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  }

  _renderActivity() {
    const t = this.t;
    const s = this._s;
    const f = s.filter;
    const entries = s.audit.map((e, idx) => {
      const who = this._who(e);
      const area = this._area(e.tool);
      const chips = this._chips(e);
      // one grouping for label, colour, filter and counter: ok, blocked, pending (approval requested), error
      const group = e.result === "ok" || e.result === "blocked" || e.result === "pending" ? e.result : "error";
      const res = { ok: t.resOk, blocked: t.resBlocked, pending: t.resPending, error: t.resError }[group];
      const what = this._toolLabel(e.tool, e.result === "ok");
      const text = [what, e.tool, who.text, ...chips, e.error || "", res, t[`area_${area}`] || area, JSON.stringify(e.params || {})].join(" ").toLowerCase();
      return { e, idx, who, area, chips, res, what, text, group };
    });
    const matches = (x, withResult = true) =>
      (!f.q || x.text.includes(f.q.toLowerCase().trim())) &&
      (!f.area || x.area === f.area) &&
      (!f.source || x.who.key === f.source) &&
      (!withResult || !f.result || x.group === f.result);
    const visible = entries.filter((x) => matches(x));
    const opt = (val, label, cur) => `<option value="${esc(val)}" ${val === cur ? "selected" : ""}>${esc(label)}</option>`;
    const areas = [...new Set(entries.map((x) => x.area))];
    const srcName = (k) => (k === "rules" ? t.srcRules : k === "ai" ? t.srcAi : this._source(k));
    const sources = [...new Map(entries.map((x) => [x.who.key, srcName(x.who.key)])).entries()];
    const count = (r) => entries.filter((x) => matches(x, false) && (!r || x.group === r)).length;
    const seg = (val, icon, label) =>
      `<button class="seg ${f.result === val ? "on" : ""}" data-action="audit-result" data-v="${val}" aria-pressed="${f.result === val}">${ico(icon)}${esc(label)}<span class="n">${count(val)}</span></button>`;
    const cols = [
      { key: "time", label: t.colTime },
      { key: "who", label: t.colWho },
      { key: "area", label: t.colArea },
      { key: "res", label: t.colResult },
    ];
    const tbar = entries.length
      ? `<div class="tbar">
          <label class="search">${ico("magnify")}<input type="search" data-filter="q" value="${esc(f.q)}" placeholder="${esc(t.search)}" aria-label="${esc(t.search)}"></label>
          <select class="fsel" data-filter="area" aria-label="${esc(t.allAreas)}">${opt("", t.allAreas, f.area)}${areas.map((a) => opt(a, t[`area_${a}`] || a, f.area)).join("")}</select>
          ${sources.length > 1 ? `<select class="fsel" data-filter="source" aria-label="${esc(t.allSources)}">${opt("", t.allSources, f.source)}${sources.map(([k, l]) => opt(k, l, f.source)).join("")}</select>` : ""}
          <div class="segs" role="group">${seg("", "format-list-bulleted", t.allResultsShort)}${seg("ok", "check-circle-outline", t.resOk)}${seg("error", "alert-circle-outline", t.resError)}${seg("blocked", "cancel", t.resBlocked)}${count("pending") || f.result === "pending" ? seg("pending", "clock-outline", t.resPending) : ""}</div>
          <span class="grow"></span>${W.columnMenu(this._layout, "audit", cols, t)}
        </div>${W.columnStyle(this._layout, "audit", cols)}`
      : "";
    const resIcon = { ok: "check-circle-outline", blocked: "cancel", pending: "clock-outline", error: "alert-circle-outline" };
    let lastDay = null;
    const rows = visible
      .map((x) => {
        const e = x.e;
        const day = this._dayLabel(e.time);
        const head = day !== lastDay ? `<tr class="dayrow"><td colspan="6">${esc(day)}</td></tr>` : "";
        lastDay = day;
        const open = s.auditOpen === x.idx;
        const params = Object.keys(e.params || {}).length ? JSON.stringify(e.params, null, 2) : "";
        // runs of Frieda Postfach name their mails: each one opens its timeline there
        const mails = this._s.overview?.postfach?.state === "running" ? (e.details?.mails || []).filter((m) => m && m.message_id) : [];
        const mailsHtml = mails.length
          ? `<div><div class="lbl">${esc(t.mailsLabel)}</div><ul class="ilist">${mails
              .map(
                (m, k) =>
                  `<li class="go" role="link" tabindex="0" data-action="mail-link" data-i="${x.idx}:${k}"><span class="i-ic">${ico("email-outline")}</span><span class="i-main">${esc(m.subject || "–")}</span><span class="i-sub">${esc(t.tlOpen)}</span></li>`
              )
              .join("")}</ul></div>`
          : "";
        const detail = open
          ? `<tr class="detail"><td colspan="6"><div class="det">
              ${e.error ? `<div class="errtext">${ico("alert-circle-outline")} ${esc(e.error)}</div>` : ""}
              ${x.chips.length ? `<div>${x.chips.map((c) => `<span class="chip">${esc(c)}</span>`).join("")}</div>` : ""}
              <div class="muted">${esc([fmtDateTime(e.time), x.who.text, t[`area_${x.area}`] || x.area].join(" · "))} · <code>${esc(e.tool)}</code></div>
              ${mailsHtml}
              ${params ? `<div><div class="lbl">${esc(t.details)}</div><pre>${esc(params)}</pre></div>` : ""}
            </div></td></tr>`
          : "";
        const tint = x.group === "error" ? "row-err" : x.group === "blocked" ? "row-warn" : "";
        return `${head}<tr data-search="" class="lrow res-${x.group} ${tint} ${open ? "open" : ""} ${this._fresh?.has(e.id) ? "fresh" : ""}">
            <td class="c-ico"><span class="aico">${ico((AREA_ICON[x.area] || AREA_ICON.other).replace("mdi:", ""))}</span></td>
            <td class="c-time num dim" title="${esc(fmtDateTime(e.time))}">${esc(fmtClock(e.time))}</td>
            <td class="c-what"><button class="rname" data-action="audit-open" data-i="${x.idx}" aria-expanded="${open}">${ico("chevron-right")}<span class="nm"><strong>${esc(x.what)}</strong>${x.chips.length ? `<small>${esc(x.chips.join(" · "))}</small>` : ""}</span></button></td>
            <td class="c-who dim">${esc(x.who.text)}</td>
            <td class="c-area dim">${esc(t[`area_${x.area}`] || x.area)}</td>
            <td class="c-res"><span class="fact res" title="${esc(e.error || x.res)}">${ico(resIcon[x.group])}${esc(x.res)}</span></td>
          </tr>${detail}`;
      })
      .join("");
    const more = s.audit.length >= s.auditLimit && s.auditLimit < 500;
    const table = `<div class="scroll"><table class="dtable ltable" data-table="audit"><thead><tr>
        <th class="c-ico"><span class="vh">${esc(t.colArea)}</span></th><th class="c-time num">${esc(t.colTime)}</th><th>${esc(t.colAction)}</th><th class="c-who">${esc(t.colWho)}</th><th class="c-area">${esc(t.colArea)}</th><th class="c-res">${esc(t.colResult)}</th>
      </tr></thead><tbody>${rows}</tbody></table></div>${W.pagerSlot("audit")}`;
    return `<div class="card">
      <div class="chead"><h2>${esc(t.activity)}</h2>
        ${W.cardMenu([s.audit.length && { action: "audit-clear", icon: "delete-sweep-outline", label: t.clearLog, danger: true, disabled: s.busy }], t)}</div>
      <p class="muted" style="margin:0 0 10px">${esc(t.activityHint)}</p>
      ${tbar}
      ${entries.length ? (visible.length ? table : `<p class="muted">${esc(t.noMatch)}</p>`) : `<p class="muted">${esc(t.noActivity)}</p>`}
      ${visible.length !== entries.length && entries.length ? `<p class="muted" style="margin:8px 0 0">${esc(fmt(t.countOf, visible.length, entries.length))}</p>` : ""}
      ${more ? `<button class="morelink" data-action="audit-more" ${s.busy ? "disabled" : ""}>${ico("chevron-down")}${esc(t.showMore)}</button>` : ""}
    </div>`;
  }

  // ---------------------------------------------------------------- render
  _render() {
    W.keepScroll(this, () => W.keepFocus(this.shadowRoot, () => this._draw()));
  }

  // Tabs: the overview (with usage, arrangeable), approvals (when switched on or with entries) and the change log.
  _tabs() {
    const t = this.t;
    const approvals = this._renderApprovals();
    const pending = (this._s.approvals?.requests || []).filter((r) => r.status === "pending").length;
    return [
      { id: "overview", label: t.overview, icon: "view-dashboard-outline" },
      approvals && { id: "approvals", label: t.approvals, icon: "check-decagram-outline", badge: pending || "", badgeLabel: fmt(t.approvalsOpen, pending) },
      { id: "activity", label: t.activity, icon: "history" },
    ].filter(Boolean);
  }

  _tab(tabs) {
    const id = this._layout.opt("tabs", "current", "overview");
    return tabs.some((x) => x.id === id) ? id : "overview";
  }

  _draw() {
    const t = this.t;
    const s = this._s;
    const ready = s.loaded && s.entryId;
    const tabs = ready ? this._tabs() : [];
    const tab = this._tab(tabs);
    const single = (id, html) => `<section class="widget w-full" data-widget="${id}">${html}</section>`;
    const content = {
      overview: () =>
        W.renderWidgets(
          this._layout,
          {
            overview: { title: t.overview, html: this._renderOverview() },
            access: { title: t.accTitle, html: this._renderAccess() },
            usage: { title: t.usage, html: this._renderUsage() },
          },
          t
        ),
      approvals: () => single("approvals", this._renderApprovals()),
      activity: () => single("activity", this._renderActivity()),
    };
    const body = !s.loaded
      ? `<p class="muted">${esc(t.loading)}</p>`
      : !s.entryId
        ? `<div class="card"><p>${esc(t.noAccount)}</p></div>`
        : `
      ${this._renderUpdateHint()}
      ${s.error ? `<div class="error" data-announce>${esc(s.error)}</div>` : ""}
      ${this._renderAccounts()}
      ${content[tab]()}`;
    W.mount(
      this.shadowRoot,
      `<style>${W.UI_STYLE}${STYLE}</style>
      <div class="toolbar"><ha-menu-button></ha-menu-button><img src="${esc(ICON_URL)}" alt=""><span>${esc(t.title)}</span><span class="grow"></span>${ready && tab === "overview" ? W.layoutButton(this._layout, t) : ""}</div>
      ${ready ? W.renderTabs(tabs, tab, t.tabsLabel) : ""}
      <div class="content widgets" ${ready ? `role="tabpanel" id="tabpanel" aria-labelledby="tab-${tab}"` : ""}>${body}</div>${this._renderConfirm()}${this._renderKeys()}`
    );
    // another tab glides in once (not with "reduce motion")
    if (this._enter && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) this.shadowRoot.querySelector(".content")?.classList.add("enter");
    this._enter = false;
    W.bindTabs(this.shadowRoot, (id) => this._goTab(id));
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu && this._hass) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    this._bind();
    W.bindWidgets(this.shadowRoot, this._layout, () => this._render());
    W.applyPaging(this.shadowRoot, this._layout, "audit", (this._s.pages ||= {}), t, 25);
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll("[data-action]").forEach((el) => {
      const action = el.dataset.action;
      const handler = {
        account: () => this._switchAccount(el.dataset.id),
        copy: () => this._copy(el.dataset.text, el),
        reload: () => window.location.reload(),
        base: () => {
          this._s.baseUrl = el.dataset.v;
          this._render();
        },
        approve: () => this._decide(el.dataset.id, "approve"),
        deny: () => this._decide(el.dataset.id, "deny"),
        "audit-clear": () => this._clearAudit(),
        "access-forget": () => this._forgetToken(el.dataset.token),
        "usage-reset": () => this._resetUsage(),
        "confirm-yes": () => this._confirmDone(true),
        "confirm-no": () => this._confirmDone(false),
        "audit-open": () => {
          const i = Number(el.dataset.i);
          this._s.auditOpen = this._s.auditOpen === i ? null : i;
          this._render();
        },
        "audit-result": () => {
          (this._s.pages ||= {}).audit = 0;
          this._s.filter = { ...this._s.filter, result: el.dataset.v };
          this._render();
        },
        "mail-link": () => {
          const [i, k] = String(el.dataset.i).split(":").map(Number);
          const m = this._s.audit?.[i]?.details?.mails?.[k];
          if (!m?.message_id) return;
          // Home Assistant's own navigation: no page reload, the Postfach panel opens the timeline
          const query = new URLSearchParams({ mail: m.message_id, account: this._s.entryId || "" });
          window.history.pushState(null, "", `/frieda-postfach?${query}`);
          window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
        },
        "audit-more": () => {
          this._s.auditLimit = Math.min(500, this._s.auditLimit + 100);
          this._call(() => this._loadAudit());
        },
      }[action];
      if (handler) el.addEventListener("click", handler);
    });
    // list entries that act as links also answer to Enter
    root.querySelectorAll('li[role="link"][data-action]').forEach((li) =>
      li.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          li.click();
        }
      })
    );
    root.querySelector(".modal")?.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape" && !this._s.keys) this._confirmDone(false);
    });
    root.querySelectorAll('[data-action="keys-close"]').forEach((el) => el.addEventListener("click", () => this._keysClose()));
    root.querySelectorAll("input[data-scope]").forEach((el) => el.addEventListener("change", () => this._setScopes(el.dataset.token)));
    root.querySelector("#acc-new-ro")?.addEventListener("change", (ev) => this._setNewReadOnly(ev.target.checked));
    root.querySelectorAll("[data-filter]").forEach((el) => {
      el.addEventListener(el.tagName === "SELECT" ? "change" : "input", () => {
        this._s.filter = { ...this._s.filter, [el.dataset.filter]: el.value };
        (this._s.pages ||= {}).audit = 0;
        this._render();
        const hits = this.shadowRoot.querySelectorAll("tr.lrow").length; // all matching entries, on every page
        W.announce(this.shadowRoot, fmt(this.t.searchHits, hits), el.tagName === "SELECT" ? 100 : 700);
      });
    });
  }
}

if (!customElements.get("friedafetch-panel")) {
  customElements.define("friedafetch-panel", FriedaPanel);
}
