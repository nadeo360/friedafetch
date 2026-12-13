"""Tool names: by area (mail_…, calendar_…, contacts_…, notes_…) since 3.0, when Frieda learned other providers.

Accounts set up before 3.0 keep the old names (icloud_…) until the option "legacy tool names" is switched off:
MCP clients store their permissions by tool name, and automations or prompts may name a tool. Inside Frieda (usage,
audit log, approvals) a tool is always recorded under its new name; the panel shows older entries under it too.
"""

from __future__ import annotations

LEGACY_NAMES: dict[str, str] = {
    # mail
    "mail_list_mailboxes": "icloud_list_mailboxes",
    "mail_search": "icloud_search_mail",
    "mail_get": "icloud_get_mail",
    "mail_send": "icloud_send_mail",
    "mail_mark": "icloud_mark_mail",
    "mail_move": "icloud_move_mail",
    "mail_delete": "icloud_delete_mail",
    "mail_stats": "icloud_mailbox_stats",
    "mail_unsubscribe": "icloud_unsubscribe",
    "mail_save_attachments": "icloud_save_attachments",
    # calendar
    "calendar_list": "icloud_list_calendars",
    "calendar_list_events": "icloud_list_events",
    "calendar_get_event": "icloud_get_event",
    "calendar_create_event": "icloud_create_event",
    "calendar_update_event": "icloud_update_event",
    "calendar_delete_event": "icloud_delete_event",
    "calendar_find_free_time": "icloud_find_free_time",
    # contacts
    "contacts_search": "icloud_search_contacts",
    "contacts_get": "icloud_get_contact",
    "contacts_create": "icloud_create_contact",
    "contacts_update": "icloud_update_contact",
    "contacts_delete": "icloud_delete_contact",
    "contacts_upcoming_birthdays": "icloud_upcoming_birthdays",
    "contacts_find_duplicates": "icloud_find_duplicate_contacts",
    # notes (iCloud only)
    "notes_list": "icloud_list_notes",
    "notes_get": "icloud_get_note",
    "notes_create": "icloud_create_note",
    "notes_update": "icloud_update_note",
    "notes_delete": "icloud_delete_note",
    # Frieda itself
    "frieda_approval_status": "icloud_approval_status",
    # Frieda Postfach
    "mail_list_rules": "icloud_list_rules",
    "mail_create_rule": "icloud_create_rule",
    "mail_update_rule": "icloud_update_rule",
    "mail_delete_rule": "icloud_delete_rule",
    "mail_run_rules": "icloud_run_rules",
    "mail_daily_overview": "icloud_daily_overview",
    "mail_for_you": "icloud_mail_for_you",
    "mail_parcels": "icloud_parcels",
    "calendar_add_proposed_event": "icloud_add_proposed_event",
}
CURRENT_NAMES: dict[str, str] = {old: new for new, old in LEGACY_NAMES.items()}


def served_name(name: str, legacy: bool) -> str:
    """The name a tool is offered under: the old one while the account keeps the legacy names."""
    return LEGACY_NAMES.get(name, name) if legacy else name


def current_name(name: str) -> str:
    """The name since 3.0 for a name from older records (or a client that still uses it)."""
    return CURRENT_NAMES.get(name, name)
