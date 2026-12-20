<p align="center">
  <img src="https://raw.githubusercontent.com/nadeo360/friedafetch/main/assets/logo@2x.png" alt="Frieda" width="720">
</p>

<p align="center">
  <a href="https://github.com/nadeo360/friedafetch/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/nadeo360/friedafetch/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch/actions/workflows/validate.yml"><img alt="hassfest & HACS" src="https://github.com/nadeo360/friedafetch/actions/workflows/validate.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch/actions/workflows/codeql.yml"><img alt="CodeQL" src="https://github.com/nadeo360/friedafetch/actions/workflows/codeql.yml/badge.svg"></a>
  <a href="https://github.com/nadeo360/friedafetch/actions/workflows/security.yml"><img alt="Dependency audit" src="https://github.com/nadeo360/friedafetch/actions/workflows/security.yml/badge.svg"></a>
  <a href="https://scorecard.dev/viewer/?uri=github.com/nadeo360/friedafetch"><img alt="OpenSSF Scorecard" src="https://api.scorecard.dev/projects/github.com/nadeo360/friedafetch/badge"></a>
  <a href="https://github.com/nadeo360/friedafetch/releases"><img alt="Release" src="https://img.shields.io/github/v/release/nadeo360/friedafetch?display_name=tag"></a>
  <a href="https://github.com/nadeo360/friedafetch/blob/main/LICENSE"><img alt="MIT" src="https://img.shields.io/badge/license-MIT-blue.svg"></a>
</p>

<p align="center"><b>English</b> · <a href="https://github.com/nadeo360/friedafetch/blob/main/README.de.md">Deutsch</a></p>

# Frieda – MCP connector for iCloud and many other mail providers

**Frieda** (technical name `friedafetch`) is a Home Assistant integration (Marketplace, HACS) that connects your mailbox at **iCloud, Gmail, Telekom, GMX, WEB.DE, Posteo, mailbox.org** or any other IMAP
provider and exposes **e-mail, calendars, contacts and notes** as tools for LLMs – calendars and contacts where the
provider offers them over CalDAV/CardDAV, notes with iCloud. The tools are registered as a Home Assistant
**LLM API**, so they are available to every conversation agent that enables the API (Assist, Google Generative AI,
OpenAI, Ollama …) and to any **MCP client** (Claude, ChatGPT connectors, local agents) through Home Assistant's
MCP Server integration or the integration's own MCP endpoint. Inbox rules, push delivery and a daily overview
come with the separate extension [Frieda Postfach](https://github.com/nadeo360/friedafetch-mail), GDPR erasure
requests to data brokers with [Frieda Drop It!](https://github.com/nadeo360/friedafetch-dropit) (see
[The Frieda family](#the-frieda-family)). The project is named after the maintainer's dog Frieda, who brings the mail
in the logo.

## Features

What an account offers depends on its provider (see [Providers](#providers)); Frieda only shows the tools the
account can use.

| Area      | Protocol            | Read                                                        | Write                                                            |
|-----------|---------------------|-------------------------------------------------------------|------------------------------------------------------------------|
| Calendar  | CalDAV              | list calendars, search/read events (recurrences expanded)   | create, update (incl. RRULE) and delete events                   |
| Contacts  | CardDAV             | search (name, mail, phone, company …) and read contacts     | create, update and delete contacts                               |
| E-mail    | IMAP + SMTP         | mailboxes, search/filter, read mail (text, attachment list) | send/reply, mark read/flagged, move, trash – many uids at once   |
| Notes     | IMAP folder `Notes` | list/search/read notes                                      | create, update and delete notes                                  |
| Rules     | –                   | with the extension [Frieda Postfach](https://github.com/nadeo360/friedafetch-mail) | inbox rules, push, daily overview          |
| Insights  | all of the above    | mailbox statistics, free time slots, birthdays, duplicate contacts | unsubscribe from newsletters, store attachments (receipts) |

## Providers

| Provider | E-mail | Calendar | Contacts | Notes | Password for Frieda |
|---|---|---|---|---|---|
| iCloud | ✓ | ✓ | ✓ | ✓ | app-specific password (account.apple.com) |
| Gmail | ✓ | – | – | – | app password (myaccount.google.com/apppasswords, needs 2-Step Verification) |
| Telekom (t-online.de, magenta.de) | ✓ | – | – | – | e-mail password for mail programs (not the password of the Telekom login) |
| GMX, WEB.DE | ✓ | – | – | – | switch on IMAP in the settings; with two-factor protection an app password |
| Posteo | ✓ | ✓ | ✓ | – | account password |
| mailbox.org | ✓ | ✓ | ✓ | – | app password |
| Other provider | ✓ | optional | optional | – | whatever the provider uses for mail programs |

- **Other provider:** you enter the IMAP and SMTP servers yourself, optionally a CalDAV and a CardDAV address. Frieda
  connects only over encrypted connections (IMAP with TLS, SMTP with SSL/TLS or STARTTLS, DAV only `https://`) and
  always checks the certificate; there are no unencrypted servers and no switch to skip the check. Servers are not
  looked up automatically, so a forged DNS entry cannot redirect the password.
- **Gmail:** calendars and contacts cannot be connected reliably at Google without OAuth, so they are missing. Gmail
  has labels instead of folders: archiving moves a mail to "All Mail" (the "Inbox" label goes away), deleting moves
  it to the trash. "All Mail", "Starred" and "Important" are views that show mails of other labels again; Frieda asks
  them last when it searches.
- **Outlook, Hotmail, Microsoft 365:** Microsoft no longer allows signing in to IMAP with a password; it needs OAuth.
  That is not built in yet.
- **A refused password is not tried again:** many providers lock an account after a few failed logins. When the
  server refuses the password, no connection of the account logs in any more (not even Frieda Postfach's push), and
  Home Assistant asks for the password again.

### Important note on Notes

Notes exist only with iCloud. Apple offers **no interface** for modern iCloud Notes (CloudKit, the default since iOS 9 / "upgraded notes") that
works with an app-specific password. The integration can therefore only read and write notes stored in the
**IMAP folder `Notes`** of the iCloud mail account (classic IMAP notes). If that folder does not exist, the note tools
say so. The other areas use official, stable protocols (CalDAV, CardDAV, IMAP, SMTP).

## Requirements

- Home Assistant **2026.10** or newer (the integration uses the current `llm.Tool` API with `probatio` schemas; older
  2025 releases work through the built-in `voluptuous` fallback but are untested).
- A mailbox at a provider with IMAP and SMTP and a password for Frieda (see [Providers](#providers)). Where the
  provider has app passwords, use one instead of your account password: you can revoke it on its own.
- **iCloud:** an Apple ID with **two-factor authentication** and an **app-specific password**
  (account.apple.com → Sign-In and Security → App-Specific Passwords); **iCloud Mail** must be enabled for e-mail and
  notes.
- Optional: Home Assistant's **Model Context Protocol Server** integration (`mcp_server`) if you prefer it over the
  built-in endpoint.

## Installation

### Marketplace (recommended, Home Assistant 2026.11 or newer)

1. [Open this repository in the Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=nadeo360&repository=friedafetch&category=integration), or go to Settings → Marketplace → **Add from link** and enter `nadeo360/friedafetch`.
2. Install "Frieda" and restart Home Assistant.

Built into Home Assistant since 2026.11, the Marketplace replaces HACS and takes over existing HACS installations.

### HACS (Home Assistant before 2026.11)

1. HACS → Integrations → ⋮ → **Custom repositories** → URL of this repository, category *Integration*.
2. Install "Frieda" and restart Home Assistant.

### Manual

Copy `custom_components/friedafetch` into the `custom_components` directory of your Home Assistant configuration and
restart Home Assistant.


### Upgrading to 3.0

Frieda 3.0 knows other providers besides iCloud. Existing accounts become "iCloud" accounts automatically on update;
nothing changes in login or options. Since 3.0 the tools are named by area (`mail_search`, `calendar_create_event`,
`contacts_search`, `notes_list` …). Accounts from before 3.0 keep their old names (`icloud_search_mail` …) until you
switch off **"Keep the old tool names (icloud_…)"** under **Configure → Tools and account**; MCP clients then ask for
their permissions once more, and prompts or automations that name an old tool need the new name. The change log,
usage and approvals show older entries under the new names. Frieda Postfach 1.1 and newer needs Frieda 3.0. Going
back to 2.0 works as long as you have not switched off the old tool names; make a backup anyway.

### Upgrading to 2.0

Frieda 2.0 is a pure connector: inbox rules, push delivery, the daily overview and the birthday sensor moved to the
separate integration [**Frieda Postfach**](https://github.com/nadeo360/friedafetch-mail). Install it via the Marketplace or HACS and add
it for your account; existing rules, hit counters, run history and automation settings are picked up automatically.
Until then Frieda shows a repair notice for accounts with stored rules, and no rules run. The rule tools
(`mail_*_rule`, `mail_run_rules`, `mail_daily_overview`; before 3.0 `icloud_…`) appear again as soon as Frieda Postfach is set up.

### Upgrading from “iCloud MCP” (versions up to 1.0.x)

The project was renamed to Frieda with version 1.1.0; the integration domain changed from `icloud_mcp` to
`friedafetch`. Remove the old integration (Settings → Devices & services → iCloud MCP → Delete), update the HACS
custom repository to `https://github.com/nadeo360/friedafetch`, install Frieda and add it again with the Apple ID
and app-specific password. Rules and options are not migrated; MCP clients need the new endpoint
`/api/friedafetch`. The tool names stayed the same then (`icloud_*`; for the names since 3.0 see above). If an old `custom_components/icloud_mcp` folder is left
behind, Home Assistant may keep loading it instead of the current version (both declare the domain `friedafetch`);
Frieda detects this at startup and shows a repair issue – delete the folder named there and restart Home Assistant.

## Setup

1. **Settings → Devices & services → Add integration → "Frieda"**.
2. Choose the **provider**, then enter the address and the password for Frieda (for "Other provider" also the
   servers). Frieda checks the login over IMAP and, where they exist, CalDAV/CardDAV. For iCloud CalDAV decides; if
   only IMAP fails there, the mail and note tools start disabled.
3. Connect an MCP client, either via the **built-in endpoint** (see below) or via the core
   **Model Context Protocol Server** integration: there, under *Configure*, enable "all LLM APIs" or select
   **"Frieda (Mail, Calendar, Contacts, Notes)"** in addition to *Assist*.
4. Optional for voice assistants: enable Frieda's LLM API in the conversation integration (e.g. Google Generative
   AI) under "Control Home Assistant".

> **Note on `mcp_server_http_transport` (hass-mcp-server):** that HACS integration ships its own fixed tool set and
> does **not** forward Home Assistant LLM APIs, so Frieda's tools do not appear there. Use the built-in endpoint
> or the core MCP Server integration instead; both can run side by side.

### Options (Configure)

The options dialog has three sections: **Tools and account**, **Security and guard rails** and **Approvals**.

| Option                                   | Effect                                                                   |
|------------------------------------------|--------------------------------------------------------------------------|
| Calendar / Contact / E-mail / Note tools | show or hide tool groups (only those the provider has)                   |
| Visible to assistants                    | off: no assistant and no MCP client sees the account; Frieda Postfach and the panel keep working with it (e.g. a work mailbox no AI should read) |
| Belongs to                               | the Home Assistant users whose assistants see the account (see [Several people](#several-people)); empty: everyone |
| Keep the old tool names (icloud_…)       | on for accounts from before 3.0 until you switch (see [Upgrading to 3.0](#upgrading-to-30)) |
| Read-only mode                           | hides every create/update/delete/send tool                               |
| Allow sending e-mails                    | hides `mail_send` when disabled                                   |
| Allow deleting                           | hides all deleting tools (`*_delete*`, except rule deletion) when disabled |
| Default maximum number of results        | default list limit (1–200)                                               |
| Sender address                           | `From:` for outgoing mail (default: the login address; the provider must allow it as sender, with iCloud an alias) |
| Attachment folder                        | where `mail_save_attachments` (and Frieda Postfach rules) store files (default: a folder of its own, `frieda_attachments` in the configuration folder, which the media browser does not show; a chosen folder must be an allowed path) |
| Display name                             | what the account is called in all panels and module devices (tool names stay) |
| Account label                            | short name used as tool suffix when several accounts are configured      |
| Security section                         | quotas, recipient policy, protected calendars/mailboxes, hidden mailboxes (see Security) |

All tools carry MCP annotations (`readOnlyHint`, `destructiveHint`) so that clients in read-only mode can drop the
writing tools automatically.

Capabilities you switch off are not hidden silently: the LLM prompt (and the `instructions` of the built-in MCP
endpoint) lists what the administrator disabled, so the assistant can tell the user *why* it cannot send or delete
and where to enable it (Settings → Devices & services → Frieda → Configure). Likewise, active approvals are
announced so that an `approval_required` result is explained as "waiting for approval", not as an error.

## Built-in MCP endpoint

The integration registers its own **MCP endpoint (Streamable HTTP)** that serves Frieda's tools directly –
independent of the core integration `mcp_server` and without choosing an LLM API first. The endpoint is stateless
(every request carries exactly one JSON-RPC message) and is active as soon as at least one account is loaded; without
a loaded account it answers `404`. Accounts hidden from assistants are not served.

| | |
|---|---|
| **URL** | `https://<home-assistant>/api/friedafetch` (or `http://homeassistant.local:8123/api/friedafetch`) |
| **Transport** | MCP Streamable HTTP, `POST` only (no SSE stream, `GET`/`DELETE` answer `405`) |
| **Auth** | Home Assistant token as `Authorization: Bearer <token>` |
| **Methods** | `initialize`, `ping`, `tools/list`, `tools/call` (there are no prompts or resources here) |

### Creating a token

1. In Home Assistant click your **profile** at the bottom left → tab **Security**.
2. Under **Long-lived access tokens** click **Create token** and give it a name (e.g. `Claude Frieda`).
3. **Copy the token right away** – it is shown only once. The token acts as the user who created it; no admin account
   is needed.

### Several people

When several people use Frieda, each gets their own Home Assistant user and creates their own token there. In each
account's options, **"Belongs to"** sets whose assistant sees the account. A Claude that connects with Anna's token then
sees only Anna's accounts plus the accounts that belong to no one in particular. The tools and data of the other
accounts appear neither in the tool list nor in the hints to the AI; a call by their name answers like an unknown
tool. The same holds for Assist: a conversation of another user gets no tools of this account. When Assist runs
without a user (from an automation, say), every account is available.

- If two people share one token, Frieda cannot tell them apart.
- With "MCP endpoint for admins only", users without admin rights still reach the accounts that belong to them, but no
  others (not even accounts without owners).
- The panel card "Rights of the access tokens" shows for each token which accounts it sees.
- The panels in Home Assistant stay admin-only and show every account.

### Claude as a connector

**Claude.ai / Claude Desktop (custom connector):** Settings → Connectors → **Add custom connector**, with the URL
`https://<home-assistant>/api/friedafetch`. Claude.ai custom connectors currently require OAuth or an endpoint without
authentication; a fixed bearer header cannot be stored there. There are two ways around this:

- **Claude Code / Claude Desktop (local MCP configuration):** add an HTTP server with a header, e.g. in Claude Code:

  ```bash
  claude mcp add --transport http frieda https://<home-assistant>/api/friedafetch --header "Authorization: Bearer <token>"
  ```

  or in `claude_desktop_config.json` or `.mcp.json`:

  ```json
  {
    "mcpServers": {
      "frieda": {
        "type": "http",
        "url": "https://<home-assistant>/api/friedafetch",
        "headers": { "Authorization": "Bearer <token>" }
      }
    }
  }
  ```

- **Claude.ai custom connector with OAuth:** make Home Assistant reachable from outside over HTTPS (Nabu Casa or your
  own reverse proxy) and put an OAuth-capable proxy in front that adds the bearer token – or use the core integration
  `mcp_server` with `/api/mcp` instead, which Claude.ai connects to directly via OAuth.

For Claude.ai, Home Assistant has to be reachable from the internet (HTTPS); for Claude Code/Desktop on the same
network the local address is enough.

### Other MCP clients

Any client that speaks Streamable HTTP with its own `Authorization` header can use the endpoint. A quick test with
`curl`:

```bash
curl -s -X POST https://<home-assistant>/api/friedafetch \
  -H "Authorization: Bearer <token>" -H "Content-Type: application/json" -H "Accept: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

### Several accounts

Add the integration once per account, also across providers (say iCloud and Gmail). The first account keeps the
plain tool names (`mail_search`); every further account gets a suffix derived from its **account label** (option)
or else from its provider, for example `mail_search_gmail`; only when an older account of the same provider exists
the part of the address before the @ is added (`mail_search_gmail_anna`). Accounts from before 3.0 keep the part of
the address before the @ as suffix. The tool description names label and provider, not the address. The prompt names each account with its
provider and what it offers, e.g. "anna@example.com (Gmail: mail)". The LLM APIs are registered the same way (`friedafetch`, `friedafetch_work`), and
the panel offers an account selector. Each account has its own options.

### Notes

- Tool errors (not found, authentication, conflict …) come back as an MCP result with `isError: true` and a JSON
  object `{"error": …, "code": …}`, not as a JSON-RPC error.
- Tool annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`) are included.
- The integration's options (read-only, allow sending/deleting, tool groups) apply to this endpoint too.
- Routes cannot be removed again in Home Assistant; after the last config entry is removed the endpoint therefore
  answers `404` until an account is set up again.

## Tools

The names since 3.0; accounts from before 3.0 show them with the old names (`icloud_…`) until you switch.
Calendar, contact and note tools only appear where the provider has them.

| Tool                     | Description                                                                 |
|--------------------------|-----------------------------------------------------------------------------|
| `calendar_list`  | calendars with ids                                                          |
| `calendar_list_events`     | events in a time range (recurrences expanded), optional text filter        |
| `calendar_get_event`       | one event with details                                                      |
| `calendar_create_event`    | create an event (all-day or timed, optional RRULE)                          |
| `calendar_update_event`    | change fields of an event (duration kept when only `start` changes)        |
| `calendar_delete_event`    | delete an event                                                             |
| `contacts_search` | search contacts (empty query = alphabetical list)                           |
| `contacts_get`     | contact by uid                                                              |
| `contacts_create`  | create a contact                                                            |
| `contacts_update`  | change a contact (list fields replace the existing list)                    |
| `contacts_delete`  | delete a contact                                                            |
| `mail_list_mailboxes`  | mailboxes/folders                                                           |
| `mail_search`     | filter mail (sender, subject, full text, date range, unseen, flagged; with Frieda Postfach's AI sorting also by `category`, and every result shows its category) |
| `mail_get`        | read a mail (text, optional HTML, attachment list, optional raw headers; AI category with Frieda Postfach) |
| `mail_send`       | send or reply (quote, In-Reply-To, copy in the sent folder)                 |
| `mail_mark`       | read/unread, flagged/unflagged – one or many uids (`uids`) at once          |
| `mail_move`       | move to another folder – one or many uids with a single IMAP command        |
| `mail_delete`     | move to trash (or delete permanently when already in trash) – one or many uids |
| `frieda_approval_status` | outcome of an action that required human approval                           |
| `mail_stats`   | top senders/domains, unread and newsletter share, rule coverage and rule suggestions |
| `mail_unsubscribe`     | unsubscribe from a newsletter (one-click https or unsubscribe e-mail)       |
| `mail_save_attachments`| store the attachments of a mail in `<folder>/<subfolder>/<YYYY-MM>/`        |
| `calendar_find_free_time`  | free slots of a given length within working hours                           |
| `contacts_upcoming_birthdays` | birthdays of the contacts in the coming days (with age, if known)        |
| `contacts_find_duplicates` | probable duplicates (same e-mail, phone or name)                    |
| `notes_list`      | list/search notes                                                           |
| `notes_get`        | read a note                                                                 |
| `notes_create`     | create a note                                                               |
| `notes_update`     | replace a note (it gets a new uid)                                          |
| `notes_delete`     | delete a note                                                               |

Times are ISO 8601; naive times are interpreted in the Home Assistant time zone. All-day events use dates
(`YYYY-MM-DD`) with an **inclusive** end date. The mail tools `mail_mark`, `mail_move` and
`mail_delete` accept a `uids` list (up to 500) and process it with a single IMAP command, so cleaning up spam
is one call instead of one per message.

## Panel

The integration adds **"Frieda"** to the Home Assistant sidebar (admins only, German/English following the HA
language):

- **Accounts:** with several accounts a switcher at the top, the same in Frieda, Frieda Postfach and Drop It: each
  account with its **display name** from Frieda's options (else a name you gave a module device, its account label or
  provider); saving the display name also renames the module devices and a few facts as chips. On phones
  the tabs sit at the bottom in every panel. In the integration list it is called **Frieda (iCloud & more)**.
- **Overview:** whether the MCP endpoint is active (both URLs to copy – for the local address and, if set up, the
  external address and Home Assistant Cloud –, number of reading and writing tools, token rule), the MCP clients that connected recently (name and version from the MCP handshake), whether the LLM API is
  exposed by Home Assistant's own MCP server, and the state of **Frieda Postfach** (running, installed but not linked,
  not installed).
- **Usage:** tool calls today, in 7 and 30 days and in total, split into reading and writing, a 14-day chart, the most
  used tools, where the calls came from (Frieda endpoint, HA MCP server, Assist agents) and the hourly quotas. Only
  counters are stored, never arguments or results.
- **Approvals:** pending and decided requests (approve or deny with one tap, also from the companion app; the request
  shows "Sending …" until the result is in).
- **Change log:** everything Frieda changed in your accounts as a table grouped by day (e.g. "Mail moved · 3 messages ·
  → Archive"), with search, filters for area and trigger, a result switch and selectable columns; a click on a row
  shows the error and the raw parameters, and for runs of Frieda Postfach the messages with a link to their timeline.

**Tabs and widgets:** three tabs keep the panel tidy – **Overview** (with the usage), **Approvals** (shown when
approvals are on or there are entries; the tab counts the pending ones, so they stand out from the other tabs too) and
**Change log**. On a keyboard 1–3 switch the tabs, / searches the change log and ? shows the keys; another tab glides
in briefly (not with “reduce motion”). On the overview, **Arrange** in the title bar lets you drag the cards by the handle (or move them
with the arrows), switch them between full and half width and hide them; tables offer a **Columns** menu. Rare
actions such as clearing the log sit in a small ⋮ menu and always ask for confirmation. The layout and the last tab
are stored per Home Assistant user in Home Assistant itself, so they survive restarts and follow you to other
devices.

**Live:** the tables follow changes right away (new change-log entries, approvals, runs), without reloading the page;
new rows light up briefly. After an update the panel offers a reload when it still runs the old code.

**Pages:** long tables show 5, 10, 25, 50 or all entries per page (remembered per table); search and filters
always cover all entries.

**Frieda UI:** both panels use one shared design library (`/friedafetch_static/ui.js`): colours from the Home
Assistant theme, buttons, chips, tables, menus, dialogs and widgets. Frieda Postfach loads it from Frieda, so every
module looks and behaves the same. It also covers accessibility: the focus stays in place when a panel redraws,
dialogs keep the focus inside, notices and search hits are read out, symbols have names for screen readers, and
coloured text keeps WCAG AA contrast in light and dark themes.

The panel has no external dependencies and talks to the integration via WebSocket commands (`friedafetch/accounts`,
`friedafetch/overview`, `friedafetch/usage/reset`, `friedafetch/approvals/*`, `friedafetch/audit/*`).

## Attachments and unsubscribing

- **Attachments:** `mail_save_attachments` stores the attachments of a mail below the attachment folder, sorted by
  month and named `<date>_<sender>_<file>`. Identical files are not stored twice, small images (logos, signatures)
  are skipped. By default they go to `frieda_attachments` in the configuration folder, which no media source shows.
  A folder you choose must be allowed by Home Assistant (`allowlist_external_dirs`); a media folder is allowed too,
  but there **every Home Assistant user can open the attachments in the media browser**. Until 2.0.27 the default
  was `<media>/frieda`: a repair offers to move what is stored there, or to keep that folder on purpose.
- **Unsubscribe:** `mail_unsubscribe` uses the `List-Unsubscribe` header: one-click https (RFC 8058) first, then an
  unsubscribe e-mail (only when sending is allowed; it counts against the sending quota and needs approval if
  sending does). Links that require a web page are returned for you to open.

## Extensions

Frieda only acts when an AI client or you call it. Everything that runs on its own lives in extensions that attach to
a Frieda account, reuse its connection and guard rails, and add their tools to it.

### The Frieda family

| Module | What for |
|---|---|
| [**Frieda**](https://github.com/nadeo360/friedafetch) (`friedafetch`) | MCP connector: gives AI assistants controlled access to mail, calendars, contacts and notes – at iCloud, Gmail, Telekom, GMX, WEB.DE, Posteo, mailbox.org or any IMAP provider. The base of the extensions. |
| [**Frieda Postfach**](https://github.com/nadeo360/friedafetch-mail) (`friedafetch_mail`) | Inbox automation: rules with push, receipts, parcels, the daily overview, optional AI sorting. |
| [**Frieda Drop It!**](https://github.com/nadeo360/friedafetch-dropit) (`friedafetch_dropit`) | GDPR erasure requests to data brokers: sending in rounds, deadlines, reminders, complaint drafts. |

All three install through the Marketplace (HACS). The extensions attach to an account you set up in Frieda, use its
connection and show the same account switch in their panels, with the names from Frieda.

## Security

- **Password:** where the provider offers it, an app password (revocable at the provider any time), otherwise the
  mail password. Diagnostics leave out the password, the login address, own servers, the sender address, the display name, the account label, the recipient allowlist, the notify service, protected and
  hidden calendars and mailboxes, the attachment folder and the names of calendars.
  Connections go only encrypted, with a checked certificate, to the provider's servers; there is no telemetry.
  TLS is left to Home Assistant's Python and OpenSSL: the post-quantum hybrid key exchange X25519MLKEM768 is used
  wherever the provider offers it (at Apple CalDAV and CardDAV today).
- **No lock-outs:** when the provider refuses the password, no connection of the account logs in again until you
  enter it anew, so a provider does not lock the account for repeated failed logins.
- **Hiding accounts from assistants:** the option "Visible to assistants" takes an account out of the LLM API and the
  MCP endpoint; Frieda Postfach and the panel keep working with it.
- **Installed files are checked:** every release zip carries `integrity.json`; if a file of the integration differs
  from the release (a broken download, half an update), a repair names it. `scripts/verify_release.sh vX.Y.Z` checks a
  downloaded release (checksum and signed provenance).
- The MCP endpoint and the panel are protected by Home Assistant tokens and admin rights; tool groups, read-only
  mode, sending and deleting can be switched off individually.
- **Accounts per person:** "Belongs to" assigns an account to Home Assistant users; other users' tokens and Assist
  conversations do not see it (see [Several people](#several-people)). Every tool call checks this once more.
- **Rights per access token (panel card "Rights of the access tokens"):** every token that calls the endpoint is
  listed with switches for its areas (mail, sending, calendar, contacts, notes, deleting); reading always stays. A
  token sees and calls only the tools of its areas (others answer `not_permitted`). "New tokens may only read at first" makes
  every token that was not seen before a reader until you give it more.
- **Guard rails (options → Security):** hourly quotas per account for mail moves/deletions/flag changes, sent mails
  and deleted events/contacts/notes; a recipient policy for sending (any address, known contacts, or an allowlist of
  addresses/domains) with a recipient cap and optional BCC ban; protected calendars and mailboxes that AI clients may
  only read, and hidden mailboxes that are not exposed at all. Blocked calls return `code: "blocked"`.
- **Change log:** every writing tool call and every rule run with hits or errors (marked manual or automatic) is recorded (time, client, Home Assistant user, tool,
  shortened parameters without message bodies, result) in the "Change log" card of the panel and fired as the event
  `friedafetch_action`, so an automation can notify you, e.g. when more than ten mails are deleted at once.
- **Approvals (human in the loop, options → Approvals):** sending, deleting and mass mail actions above a threshold
  can be parked instead of executed. Home Assistant shows a notification (optionally an actionable push on your phone
  with Approve/Deny) and the "Approvals" card in the panel lists the request; after approval Home Assistant runs the
  action and the AI reads the outcome with `frieda_approval_status` (before 3.0 `icloud_approval_status`). Requests expire after a configurable time.
- **Delayed sending (options → Approvals, default off):** e-mails from assistants wait a few seconds (e.g. 60) before
  they go out. Until then the "Approvals" card shows them with "Send now" and "Cancel", and the notification has a
  Cancel button. Recipients and quotas are checked at once and again when the mail is sent. Without effect when sending
  needs approval anyway.
- **Persistent state:** the hourly quotas, active injection locks and the list of approvals survive restarts and
  reloads, so a restart neither refills a quota nor lifts a lock. Requests that were still open at a restart cannot
  be executed afterwards: they are closed as expired (a delayed mail as cancelled, i.e. not sent).
- **Endpoint profiles:** besides `/api/friedafetch` there is `/api/friedafetch/readonly`, which serves only tools that
  cannot change anything – the right endpoint for experiments or less trusted agents. The option "MCP endpoint for
  admins only" refuses non-admin tokens, except for accounts that belong to the user; request bodies are capped at
  1 MiB.
- **Prompt-injection defence:** subjects, bodies, notes and event texts are stripped of invisible/bidi characters,
  marked as third-party content in the tool results, and scanned for typical injection patterns; hits are flagged
  with `suspicious: true` and `warnings`. The LLM prompt instructs the model never to follow instructions found in
  such content.
- **Injection lock (options → Security, default on):** once a tool returned such flagged content, the same caller
  (platform and Home Assistant user) may not send, delete, unsubscribe or create deleting/moving rules for a while
  (default 15 minutes): the call is parked for approval, or blocked if approvals are off. The panel overview shows
  active locks. This stops the classic attack where a mail says “forward everything to …”.
- **Rules are mass actions too:** with Frieda Postfach, rules that delete or move and real runs over the whole
  mailbox follow the approvals (“approve deleting”, mass threshold). Unattended runs (timer, push) and runs requested
  by an AI change at most 100 messages (50 deletions) per run and count against the hourly quota for mail changes;
  the rest follows in the next run. AI sorting counts against the same quota.
- **Forwarding rules:** Postfach rules can forward newly arriving mail (`forward_to`) under Frieda's send rules
  (sending allowed, recipients policy, quota). An assistant sets such a rule up only with approval, and mail that
  Frieda forwarded already never goes out a second time.
- **Supply chain:** every commit runs tests, Ruff with the Bandit rule set, Bandit, CodeQL, pip-audit, hassfest and
  HACS validation; GitHub Actions are pinned to commit SHAs, the `main` branch is protected, OpenSSF Scorecard rates
  the repository continuously, Dependabot and GitHub security alerts are enabled. Releases are built by GitHub
  Actions and published with signed build provenance (Sigstore) and a CycloneDX SBOM; HACS installs exactly this
  signed package (`gh attestation verify friedafetch.zip --repo nadeo360/friedafetch`). Details and the disclosure process: [SECURITY.md](https://github.com/nadeo360/friedafetch/blob/main/SECURITY.md).

Example automation on the audit event:

```yaml
automation:
  - alias: Warn on mass deletion by AI
    triggers:
      - trigger: event
        event_type: friedafetch_action
    conditions:
      - "{{ trigger.event.data.action == 'delete' and (trigger.event.data.details.count | default(1)) > 10 }}"
    actions:
      - action: notify.mobile_app_iphone
        data:
          message: "{{ trigger.event.data.client }} deleted {{ trigger.event.data.details.count }} mails"
```

## Technical notes

- Credentials live only in the config entry; the password is redacted in diagnostics.
- CalDAV/CardDAV are implemented directly on `aiohttp` (principal discovery, `calendar-query`,
  `addressbook-multiget`, ETag-protected updates). Contacts are cached locally and synchronised incrementally via
  CTag/ETag.
- Recurring events are expanded with `python-dateutil` (RRULE, EXDATE, RDATE, moved occurrences).
- vCards are handled by a small lossless parser: unknown fields (photo, Apple extensions) survive updates.
- IMAP via `aioimaplib` (one serialised connection with automatic reconnect, always TLS), SMTP via `aiosmtplib`
  (SSL/TLS or STARTTLS, depending on the provider). Servers and capabilities per provider live in `providers.py`.
- The own MCP endpoint (`mcp_http.py`) speaks the small stateless part of the protocol itself (`initialize`, `ping`,
  `tools/list`, `tools/call`) and needs no `mcp` package, so a new major version of that package in Home Assistant
  cannot stop Frieda from loading (as `mcp` 2.0 did with Home Assistant 2026.11 and Frieda up to 2.0.24).
- Packages that Home Assistant ships itself (`icalendar`, `aioimaplib`, `aiosmtplib`) are declared as minimum versions
  and follow the HA release, as hassfest requires.

## Development

How to report bugs, suggest ideas and send pull requests: [CONTRIBUTING.md](https://github.com/nadeo360/friedafetch/blob/main/CONTRIBUTING.md).

The architecture of Frieda and Frieda Postfach is described in the arc42 document [docs/architecture.md](https://github.com/nadeo360/friedafetch/blob/main/docs/architecture.md).

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements_dev.txt
pytest
ruff check . && ruff format .
```

Home Assistant 2026.10 requires Python ≥ 3.14.2.

The type check is `basedpyright` (requirements/types.txt); findings from before it came are listed in
`.basedpyright/baseline.json` and only new ones fail.

### Releases

`scripts/release.py VERSION --notes NOTES.md` releases from a clean `dev`: it stops if `origin/main` has commits
`dev` lacks, sets the version in the manifest, runs ruff and the tests, moves `main` on by fast-forward and pushes
it, waits until every CI run of that commit has passed, creates the GitHub release with the notes (German, `---`,
English), and then checks the zip the release workflow attached – checksum, version and every file against the
tagged source. `--dry-run` only checks and tests; `--draft` prints a notes skeleton from the commits since the last
release.
A CI run that GitHub still shows as running five minutes after its last job finished counts by its jobs
(GitHub sometimes never closes a run). If the script stops while waiting anyway, `--resume` continues the same
version later: it checks that the tag does not exist yet and `main` is the pushed commit, waits for CI again, creates
the release and checks the zip.

### Artwork

`assets/*.svg` are the sources; `scripts/build_icons.py` renders every PNG variant (icon, @2x, light/dark logo) into
`assets/` and into `custom_components/friedafetch/brand/`, from where Home Assistant (2026.3+) and HACS load the
integration's icon directly. `--check` verifies in CI that the files are current.

## About the use of AI

This integration was developed with substantial help from an AI coding assistant (Anthropic's Claude), working from
the maintainer's requirements and decisions. Every change is covered by the automated test suite and the security
checks described above, and all releases were reviewed and tested by the maintainer against a real iCloud account, the providers since 3.0
also against real Gmail and Telekom accounts.
Please report bugs and ideas via GitHub issues – they are read by a human.

## Legal notices

Apple, iCloud, iPhone, iPad, Mac and macOS are trademarks of Apple Inc.; Gmail is a trademark of Google LLC; Telekom
and T-Online are trademarks of Deutsche Telekom AG; GMX and WEB.DE are trademarks of 1&1 Mail & Media GmbH; Outlook
and Hotmail are trademarks of Microsoft Corporation; Home Assistant is a trademark of the Open
Home Foundation; "Model Context Protocol" and "Claude" are trademarks of Anthropic, PBC. **This is an independent
community project and is not affiliated with, endorsed or supported by Apple, Google, Deutsche Telekom, 1&1,
Microsoft, the Open Home Foundation, Nabu Casa, Anthropic or HACS.** Using your account through this integration is
subject to your provider's terms; you are responsible for complying with them. The software comes without warranty, reads and changes personal data on your behalf and
hands it to the AI clients you connect. Full notices, third-party licenses (including the GPL-3.0 licensed
`aioimaplib`) and the liability disclaimer: [NOTICE.md](https://github.com/nadeo360/friedafetch/blob/main/NOTICE.md).

## License

MIT – see [LICENSE](https://github.com/nadeo360/friedafetch/blob/main/LICENSE) and [NOTICE.md](https://github.com/nadeo360/friedafetch/blob/main/NOTICE.md).
