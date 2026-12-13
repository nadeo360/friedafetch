"""Config flow for Frieda."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify
from homeassistant.util.ssl import client_context

from .accounts import clear_device_names, given_name
from .caldav_client import ICloudCalDav
from .carddav_client import ICloudCardDav
from .const import (
    CONF_ACCOUNT_LABEL,
    CONF_ALLOW_DELETE,
    CONF_ALLOW_SEND_MAIL,
    CONF_APP_PASSWORD,
    CONF_APPLE_ID,
    CONF_APPROVAL_DELETE,
    CONF_APPROVAL_MASS,
    CONF_APPROVAL_NOTIFY,
    CONF_APPROVAL_SEND,
    CONF_APPROVAL_TIMEOUT,
    CONF_ATTACHMENTS_DIR,
    CONF_DISPLAY_NAME,
    CONF_ENABLE_CALENDAR,
    CONF_ENABLE_CONTACTS,
    CONF_ENABLE_MAIL,
    CONF_ENABLE_NOTES,
    CONF_ENDPOINT_ADMIN_ONLY,
    CONF_EXPOSE,
    CONF_FROM_ADDRESS,
    CONF_HIDDEN_MAILBOXES,
    CONF_INJECTION_LOCK,
    CONF_INJECTION_LOCK_MINUTES,
    CONF_LEGACY_TOOL_NAMES,
    CONF_LIMIT_ITEM_DELETE,
    CONF_LIMIT_MAIL_MODIFY,
    CONF_LIMIT_MAIL_SEND,
    CONF_MAX_RESULTS,
    CONF_OWNERS,
    CONF_PROTECTED_CALENDARS,
    CONF_PROTECTED_MAILBOXES,
    CONF_READ_ONLY,
    CONF_SEND_ALLOW_BCC,
    CONF_SEND_ALLOWLIST,
    CONF_SEND_DELAY,
    CONF_SEND_MAX_RECIPIENTS,
    CONF_SEND_POLICY,
    DEFAULT_ALLOW_DELETE,
    DEFAULT_ALLOW_SEND_MAIL,
    DEFAULT_APPROVAL_DELETE,
    DEFAULT_APPROVAL_MASS,
    DEFAULT_APPROVAL_SEND,
    DEFAULT_APPROVAL_TIMEOUT,
    DEFAULT_ENABLE_CALENDAR,
    DEFAULT_ENABLE_CONTACTS,
    DEFAULT_ENABLE_MAIL,
    DEFAULT_ENABLE_NOTES,
    DEFAULT_ENDPOINT_ADMIN_ONLY,
    DEFAULT_EXPOSE,
    DEFAULT_INJECTION_LOCK,
    DEFAULT_INJECTION_LOCK_MINUTES,
    DEFAULT_LEGACY_TOOL_NAMES,
    DEFAULT_LIMIT_ITEM_DELETE,
    DEFAULT_LIMIT_MAIL_MODIFY,
    DEFAULT_LIMIT_MAIL_SEND,
    DEFAULT_MAX_RESULTS,
    DEFAULT_READ_ONLY,
    DEFAULT_SEND_ALLOW_BCC,
    DEFAULT_SEND_DELAY,
    DEFAULT_SEND_MAX_RECIPIENTS,
    DEFAULT_SEND_POLICY,
    DISPLAY_NAME_MAX,
    DOMAIN,
    MAX_INJECTION_LOCK_MINUTES,
    MAX_RESULTS_LIMIT,
    MAX_SEND_DELAY,
    REQUEST_TIMEOUT,
    SEND_POLICIES,
)
from .dav import DavAuthError, DavClient, DavError
from .mail import ICloudMail, MailAuthError, MailError
from .providers import (
    CONF_CALDAV_URL,
    CONF_CARDDAV_URL,
    CONF_IMAP_HOST,
    CONF_IMAP_PORT,
    CONF_PROVIDER,
    CONF_SMTP_HOST,
    CONF_SMTP_PORT,
    CONF_SMTP_SECURITY,
    ICLOUD,
    OTHER,
    PROVIDERS,
    SMTP_SSL,
    SMTP_STARTTLS,
    has_calendar,
    has_contacts,
    has_notes,
    provider_of,
)
from .schema import vol

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PROVIDER, default=ICLOUD): SelectSelector(
            SelectSelectorConfig(options=list(PROVIDERS), translation_key="provider", mode=SelectSelectorMode.LIST)
        ),
    }
)
_LOGIN = {
    vol.Required(CONF_APPLE_ID): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")),
    vol.Required(CONF_APP_PASSWORD): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
    ),
}
STEP_LOGIN_SCHEMA = vol.Schema(_LOGIN)
STEP_SERVER_SCHEMA = vol.Schema(
    {
        **_LOGIN,
        vol.Required(CONF_IMAP_HOST): TextSelector(),
        vol.Required(CONF_IMAP_PORT, default=993): NumberSelector(
            NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
        ),
        vol.Required(CONF_SMTP_HOST): TextSelector(),
        vol.Required(CONF_SMTP_PORT, default=465): NumberSelector(
            NumberSelectorConfig(min=1, max=65535, mode=NumberSelectorMode.BOX)
        ),
        vol.Required(CONF_SMTP_SECURITY, default=SMTP_SSL): SelectSelector(
            SelectSelectorConfig(options=[SMTP_SSL, SMTP_STARTTLS], translation_key="smtp_security")
        ),
        vol.Optional(CONF_CALDAV_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        vol.Optional(CONF_CARDDAV_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
    }
)
STEP_REAUTH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_APP_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
        ),
    }
)


OPTIONS_LOOKUP_TIMEOUT = 8  # seconds a form waits for mailbox or calendar names from iCloud


async def _bounded(coro: Any, fallback: Any) -> Any:
    """Result of coro, or fallback if iCloud does not answer in time (the selectors then take custom values)."""
    try:
        return await asyncio.wait_for(coro, OPTIONS_LOOKUP_TIMEOUT)
    except TimeoutError:
        return fallback


class CannotConnect(Exception):
    """The provider's servers are not reachable."""


class InvalidAuth(Exception):
    """Credentials rejected."""


class DavFailed(Exception):
    """The calendar or contacts server given for the account did not answer as one."""


def _host_ok(value: str) -> bool:
    """A bare host name or address: no scheme, path, port or spaces (the ports have fields of their own)."""
    return bool(value) and len(value) <= 253 and all(c.isalnum() or c in ".-" for c in value)


def _server_data(user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """The servers of a provider the user enters, checked (only TLS: DAV addresses must be https)."""
    errors: dict[str, str] = {}
    data: dict[str, Any] = {}
    for key in (CONF_IMAP_HOST, CONF_SMTP_HOST):
        value = str(user_input.get(key) or "").strip().lower()
        if not _host_ok(value):
            errors[key] = "invalid_host"
        data[key] = value
    data[CONF_IMAP_PORT] = int(user_input.get(CONF_IMAP_PORT) or 993)
    data[CONF_SMTP_PORT] = int(user_input.get(CONF_SMTP_PORT) or 465)
    data[CONF_SMTP_SECURITY] = (
        user_input.get(CONF_SMTP_SECURITY)
        if user_input.get(CONF_SMTP_SECURITY) in (SMTP_SSL, SMTP_STARTTLS)
        else SMTP_SSL
    )
    for key in (CONF_CALDAV_URL, CONF_CARDDAV_URL):
        value = str(user_input.get(key) or "").strip()
        if value and not value.lower().startswith("https://"):
            errors[key] = "https_only"
        if value:
            data[key] = value
    return data, errors


async def validate_credentials(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, Any]:
    """Check the login of an account.

    iCloud: CalDAV decides (mail may be switched off in iCloud, then the mail tools start disabled). Other
    providers: the IMAP login decides; a calendar or contacts server given as well must accept the login too.
    """
    login, password = data[CONF_APPLE_ID], data[CONF_APP_PASSWORD]
    provider = provider_of(data)
    session = async_get_clientsession(hass)
    dav = DavClient(session, login, password, timeout=REQUEST_TIMEOUT)
    icloud = provider.id == ICLOUD
    if icloud:
        try:
            await ICloudCalDav(dav, provider.caldav_url or "", dt_util.get_default_time_zone()).async_discover()
        except DavAuthError as err:
            raise InvalidAuth from err
        except DavError as err:
            raise CannotConnect from err

    mail = ICloudMail(
        login,
        password,
        from_address=login,
        imap_host=provider.imap_host,
        imap_port=provider.imap_port,
        smtp_host=provider.smtp_host,
        smtp_port=provider.smtp_port,
        smtp_ssl=provider.smtp_security == SMTP_SSL,
        timeout=REQUEST_TIMEOUT,
        ssl_context=client_context(),
        provider=provider.id,
    )
    mail_ok = True
    try:
        await mail.async_test_login()
    except MailAuthError as err:
        if not icloud:
            raise InvalidAuth from err
        _LOGGER.warning("iCloud Mail login failed, mail/notes tools will be disabled: %s", err)
        mail_ok = False
    except MailError as err:
        if not icloud:
            raise CannotConnect from err
        _LOGGER.warning("iCloud Mail login failed, mail/notes tools will be disabled: %s", err)
        mail_ok = False
    if not icloud:
        try:
            if provider.caldav_url:
                await ICloudCalDav(dav, provider.caldav_url, dt_util.get_default_time_zone()).async_discover()
            if provider.carddav_url:
                await ICloudCardDav(dav, provider.carddav_url).async_discover()
        except DavAuthError as err:
            raise InvalidAuth from err
        except DavError as err:
            raise DavFailed from err
    return {"mail_available": mail_ok}


def _normalize_apple_id(value: str) -> str:
    return value.strip().lower()


class ICloudMcpConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow."""

    VERSION = 1
    MINOR_VERSION = 2  # 1.2: provider in the data, option legacy_tool_names (Frieda 3.0)

    def __init__(self) -> None:
        self._reauth_entry: ConfigEntry | None = None
        self._provider = ICLOUD

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> ICloudMcpOptionsFlow:
        return ICloudMcpOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Which provider: the servers follow from it (or the user enters them for "other")."""
        if user_input is not None:
            self._provider = user_input[CONF_PROVIDER] if user_input[CONF_PROVIDER] in PROVIDERS else ICLOUD
            return await (self.async_step_server() if self._provider == OTHER else self.async_step_login())
        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA)

    def _placeholders(self) -> dict[str, str]:
        p = PROVIDERS[self._provider]
        return {"provider": p.name, "help_url": p.help_url}

    async def async_step_login(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Login and password of a known provider."""
        errors: dict[str, str] = {}
        if user_input is not None:
            result = await self._async_try_create({CONF_PROVIDER: self._provider}, user_input, errors)
            if result is not None:
                return result
        return self.async_show_form(
            step_id="login" if self._provider != ICLOUD else "icloud",
            data_schema=self.add_suggested_values_to_schema(STEP_LOGIN_SCHEMA, user_input or {}),
            errors=errors,
            description_placeholders=self._placeholders(),
        )

    async def async_step_icloud(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """iCloud has its own texts (Apple ID, app-specific password)."""
        return await self.async_step_login(user_input)

    async def async_step_server(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A provider Frieda has no profile for: the user enters its servers (TLS only)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            servers, errors = _server_data(user_input)
            if not errors:
                result = await self._async_try_create({CONF_PROVIDER: OTHER, **servers}, user_input, errors)
                if result is not None:
                    return result
        return self.async_show_form(
            step_id="server",
            data_schema=self.add_suggested_values_to_schema(STEP_SERVER_SCHEMA, user_input or {}),
            errors=errors,
        )

    async def _async_try_create(
        self, base: dict[str, Any], user_input: dict[str, Any], errors: dict[str, str]
    ) -> ConfigFlowResult | None:
        login = _normalize_apple_id(user_input[CONF_APPLE_ID])
        password = str(user_input[CONF_APP_PASSWORD]).strip()
        await self.async_set_unique_id(login)
        self._abort_if_unique_id_configured()
        data = {**base, CONF_APPLE_ID: login, CONF_APP_PASSWORD: password, CONF_FROM_ADDRESS: login}
        try:
            info = await validate_credentials(self.hass, data)
        except InvalidAuth:
            errors["base"] = "invalid_auth"
        except CannotConnect:
            errors["base"] = "cannot_connect"
        except DavFailed:
            errors["base"] = "dav_failed"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error validating the login")
            errors["base"] = "unknown"
        else:
            mail = info["mail_available"]
            return self.async_create_entry(
                title=login,
                data=data,
                options={
                    CONF_ENABLE_CALENDAR: DEFAULT_ENABLE_CALENDAR and has_calendar(data),
                    CONF_ENABLE_CONTACTS: DEFAULT_ENABLE_CONTACTS and has_contacts(data),
                    CONF_ENABLE_MAIL: mail,
                    CONF_ENABLE_NOTES: mail and has_notes(data),
                    CONF_READ_ONLY: DEFAULT_READ_ONLY,
                    CONF_ALLOW_SEND_MAIL: DEFAULT_ALLOW_SEND_MAIL,
                    CONF_ALLOW_DELETE: DEFAULT_ALLOW_DELETE,
                    CONF_MAX_RESULTS: DEFAULT_MAX_RESULTS,
                },
            )
        return None

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        self._reauth_entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if self._reauth_entry is None:
            return self.async_abort(reason="reauth_failed")
        apple_id = self._reauth_entry.data[CONF_APPLE_ID]
        if user_input is not None:
            password = user_input[CONF_APP_PASSWORD].strip()
            try:
                await validate_credentials(self.hass, {**self._reauth_entry.data, CONF_APP_PASSWORD: password})
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except DavFailed:
                errors["base"] = "dav_failed"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error during reauth")
                errors["base"] = "unknown"
            else:
                return self.async_update_reload_and_abort(
                    self._reauth_entry,
                    data_updates={CONF_APP_PASSWORD: password},
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_SCHEMA,
            description_placeholders={
                "apple_id": apple_id,
                "provider": PROVIDERS[provider_of(self._reauth_entry.data).id].name or apple_id,
            },
            errors=errors,
        )


async def _people(hass: HomeAssistant) -> dict[str, str]:
    """The Home Assistant users an account can belong to (id: name), by name; no system users."""
    users = [u for u in await hass.auth.async_get_users() if not u.system_generated and u.is_active]
    return {u.id: u.name or u.id for u in sorted(users, key=lambda u: (u.name or "").casefold())}


class ICloudMcpOptionsFlow(OptionsFlow):
    """Options in three groups: tools, security guard rails, rules."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=["tools", "security", "approvals"])

    def _save(self, changes: dict[str, Any]) -> ConfigFlowResult:
        return self.async_create_entry(title="", data={**self.config_entry.options, **changes})

    # ----------------------------------------------------------------- tools
    async def async_step_tools(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_MAX_RESULTS] = int(user_input.get(CONF_MAX_RESULTS, DEFAULT_MAX_RESULTS))
            user_input[CONF_ACCOUNT_LABEL] = slugify(str(user_input.get(CONF_ACCOUNT_LABEL) or ""), separator="_")
            name = " ".join(str(user_input.get(CONF_DISPLAY_NAME) or "").split())[:DISPLAY_NAME_MAX]
            user_input[CONF_DISPLAY_NAME] = name
            # an empty choice is no key at all: without this the old owners would stay
            user_input[CONF_OWNERS] = [str(u) for u in user_input.get(CONF_OWNERS) or []]
            if name != self.config_entry.options.get(CONF_DISPLAY_NAME, ""):
                # the name lives here from now on: the modules' devices take it, names given to them by hand go
                clear_device_names(self.hass, self.config_entry.entry_id)
            if not user_input.get(CONF_FROM_ADDRESS):
                user_input[CONF_FROM_ADDRESS] = self.config_entry.data[CONF_APPLE_ID]
            user_input[CONF_ATTACHMENTS_DIR] = str(user_input.get(CONF_ATTACHMENTS_DIR) or "").strip()
            folder = user_input[CONF_ATTACHMENTS_DIR]
            if folder and not await self.hass.async_add_executor_job(self.hass.config.is_allowed_path, folder):
                errors[CONF_ATTACHMENTS_DIR] = "path_not_allowed"
            else:
                return self._save(user_input)
        opts = {**self.config_entry.options, **(user_input or {})}
        data = self.config_entry.data
        people = await _people(self.hass)
        schema = vol.Schema(
            {
                # calendar, contacts and notes only where the provider has them
                **(
                    {
                        vol.Required(
                            CONF_ENABLE_CALENDAR, default=opts.get(CONF_ENABLE_CALENDAR, DEFAULT_ENABLE_CALENDAR)
                        ): BooleanSelector()
                    }
                    if has_calendar(data)
                    else {}
                ),
                **(
                    {
                        vol.Required(
                            CONF_ENABLE_CONTACTS, default=opts.get(CONF_ENABLE_CONTACTS, DEFAULT_ENABLE_CONTACTS)
                        ): BooleanSelector()
                    }
                    if has_contacts(data)
                    else {}
                ),
                vol.Required(
                    CONF_ENABLE_MAIL, default=opts.get(CONF_ENABLE_MAIL, DEFAULT_ENABLE_MAIL)
                ): BooleanSelector(),
                **(
                    {
                        vol.Required(
                            CONF_ENABLE_NOTES, default=opts.get(CONF_ENABLE_NOTES, DEFAULT_ENABLE_NOTES)
                        ): BooleanSelector()
                    }
                    if has_notes(data)
                    else {}
                ),
                vol.Required(CONF_EXPOSE, default=opts.get(CONF_EXPOSE, DEFAULT_EXPOSE)): BooleanSelector(),
                vol.Optional(
                    CONF_OWNERS,
                    description={"suggested_value": [u for u in opts.get(CONF_OWNERS) or [] if u in people]},
                ): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=uid, label=name) for uid, name in people.items()],
                        multiple=True,
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_LEGACY_TOOL_NAMES, default=opts.get(CONF_LEGACY_TOOL_NAMES, DEFAULT_LEGACY_TOOL_NAMES)
                ): BooleanSelector(),
                vol.Required(CONF_READ_ONLY, default=opts.get(CONF_READ_ONLY, DEFAULT_READ_ONLY)): BooleanSelector(),
                vol.Required(
                    CONF_ALLOW_SEND_MAIL, default=opts.get(CONF_ALLOW_SEND_MAIL, DEFAULT_ALLOW_SEND_MAIL)
                ): BooleanSelector(),
                vol.Required(
                    CONF_ALLOW_DELETE, default=opts.get(CONF_ALLOW_DELETE, DEFAULT_ALLOW_DELETE)
                ): BooleanSelector(),
                vol.Required(CONF_MAX_RESULTS, default=opts.get(CONF_MAX_RESULTS, DEFAULT_MAX_RESULTS)): NumberSelector(
                    NumberSelectorConfig(min=1, max=MAX_RESULTS_LIMIT, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Optional(
                    CONF_DISPLAY_NAME,
                    description={
                        # the name the account had so far (a device name given by hand) is the starting value
                        "suggested_value": opts.get(CONF_DISPLAY_NAME)
                        or given_name(self.hass, self.config_entry.entry_id)
                        or ""
                    },
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_ACCOUNT_LABEL, description={"suggested_value": opts.get(CONF_ACCOUNT_LABEL, "")}
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_FROM_ADDRESS,
                    description={
                        "suggested_value": opts.get(CONF_FROM_ADDRESS)
                        or data.get(CONF_FROM_ADDRESS)
                        or data[CONF_APPLE_ID]
                    },
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
                vol.Optional(
                    CONF_ATTACHMENTS_DIR, description={"suggested_value": opts.get(CONF_ATTACHMENTS_DIR) or ""}
                ): TextSelector(),
            }
        )
        return self.async_show_form(step_id="tools", data_schema=schema, errors=errors)

    # -------------------------------------------------------------- security
    def _runtime(self):
        return getattr(self.config_entry, "runtime_data", None)

    async def _mailbox_options(self) -> list[str]:
        clients = self._runtime()
        if clients is None:
            return []
        try:
            return [b["name"] for b in await clients.mail.async_mailboxes()]
        except Exception:  # noqa: BLE001 - selector then accepts custom values only
            return []

    async def _calendar_options(self) -> list[dict[str, str]]:
        clients = self._runtime()
        if clients is None or "calendar" not in clients.features:
            return []
        try:
            return [{"value": c.id, "label": c.name} for c in await clients.caldav.async_calendars()]
        except Exception:  # noqa: BLE001
            return []

    async def async_step_security(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            for key in (CONF_LIMIT_MAIL_MODIFY, CONF_LIMIT_MAIL_SEND, CONF_LIMIT_ITEM_DELETE, CONF_SEND_MAX_RECIPIENTS):
                user_input[key] = int(user_input.get(key, 0) or 0)
            user_input[CONF_INJECTION_LOCK_MINUTES] = int(
                user_input.get(CONF_INJECTION_LOCK_MINUTES, DEFAULT_INJECTION_LOCK_MINUTES)
                or DEFAULT_INJECTION_LOCK_MINUTES
            )
            # cleared optional fields are left out by the frontend: store them as empty
            for key in (CONF_PROTECTED_CALENDARS, CONF_PROTECTED_MAILBOXES, CONF_HIDDEN_MAILBOXES):
                user_input[key] = list(user_input.get(key) or [])
            raw_allow = user_input.get(CONF_SEND_ALLOWLIST) or ""
            user_input[CONF_SEND_ALLOWLIST] = [
                a.strip().lower() for a in str(raw_allow).replace(";", ",").replace("\n", ",").split(",") if a.strip()
            ]
            return self._save(user_input)
        opts = self.config_entry.options
        # both lists come from iCloud: ask at the same time, and never let the form wait long for them
        mailboxes, calendars = await asyncio.gather(
            _bounded(self._mailbox_options(), []), _bounded(self._calendar_options(), [])
        )

        def multi(options: list, current: list) -> SelectSelector:
            # one shape for all entries: mixing plain strings with {value, label} is rejected by the selector
            items = [o if isinstance(o, dict) else {"value": o, "label": o} for o in options]
            known = {o["value"] for o in items}
            extra = [{"value": v, "label": v} for v in current if v not in known]  # e.g. a mailbox that is gone
            return SelectSelector(
                SelectSelectorConfig(
                    options=[*items, *extra], multiple=True, custom_value=True, mode=SelectSelectorMode.DROPDOWN
                )
            )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_LIMIT_MAIL_MODIFY, default=opts.get(CONF_LIMIT_MAIL_MODIFY, DEFAULT_LIMIT_MAIL_MODIFY)
                ): NumberSelector(NumberSelectorConfig(min=0, max=100000, step=1, mode=NumberSelectorMode.BOX)),
                vol.Required(
                    CONF_LIMIT_MAIL_SEND, default=opts.get(CONF_LIMIT_MAIL_SEND, DEFAULT_LIMIT_MAIL_SEND)
                ): NumberSelector(NumberSelectorConfig(min=0, max=10000, step=1, mode=NumberSelectorMode.BOX)),
                vol.Required(
                    CONF_LIMIT_ITEM_DELETE, default=opts.get(CONF_LIMIT_ITEM_DELETE, DEFAULT_LIMIT_ITEM_DELETE)
                ): NumberSelector(NumberSelectorConfig(min=0, max=10000, step=1, mode=NumberSelectorMode.BOX)),
                vol.Required(CONF_SEND_POLICY, default=opts.get(CONF_SEND_POLICY, DEFAULT_SEND_POLICY)): SelectSelector(
                    SelectSelectorConfig(
                        options=list(SEND_POLICIES), translation_key="send_policy", mode=SelectSelectorMode.DROPDOWN
                    )
                ),
                vol.Optional(
                    CONF_SEND_ALLOWLIST, description={"suggested_value": ", ".join(opts.get(CONF_SEND_ALLOWLIST) or [])}
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Required(
                    CONF_SEND_MAX_RECIPIENTS,
                    default=opts.get(CONF_SEND_MAX_RECIPIENTS, DEFAULT_SEND_MAX_RECIPIENTS),
                ): NumberSelector(NumberSelectorConfig(min=0, max=500, step=1, mode=NumberSelectorMode.BOX)),
                vol.Required(
                    CONF_SEND_ALLOW_BCC, default=opts.get(CONF_SEND_ALLOW_BCC, DEFAULT_SEND_ALLOW_BCC)
                ): BooleanSelector(),
                vol.Required(
                    CONF_INJECTION_LOCK, default=opts.get(CONF_INJECTION_LOCK, DEFAULT_INJECTION_LOCK)
                ): BooleanSelector(),
                vol.Required(
                    CONF_INJECTION_LOCK_MINUTES,
                    default=opts.get(CONF_INJECTION_LOCK_MINUTES, DEFAULT_INJECTION_LOCK_MINUTES),
                ): NumberSelector(
                    NumberSelectorConfig(min=1, max=MAX_INJECTION_LOCK_MINUTES, step=1, mode=NumberSelectorMode.BOX)
                ),
                vol.Required(
                    CONF_ENDPOINT_ADMIN_ONLY, default=opts.get(CONF_ENDPOINT_ADMIN_ONLY, DEFAULT_ENDPOINT_ADMIN_ONLY)
                ): BooleanSelector(),
                vol.Optional(
                    CONF_PROTECTED_CALENDARS,
                    description={"suggested_value": list(opts.get(CONF_PROTECTED_CALENDARS) or [])},
                ): multi(calendars, list(opts.get(CONF_PROTECTED_CALENDARS) or [])),
                vol.Optional(
                    CONF_PROTECTED_MAILBOXES,
                    description={"suggested_value": list(opts.get(CONF_PROTECTED_MAILBOXES) or [])},
                ): multi(mailboxes, list(opts.get(CONF_PROTECTED_MAILBOXES) or [])),
                vol.Optional(
                    CONF_HIDDEN_MAILBOXES, description={"suggested_value": list(opts.get(CONF_HIDDEN_MAILBOXES) or [])}
                ): multi(mailboxes, list(opts.get(CONF_HIDDEN_MAILBOXES) or [])),
            }
        )
        return self.async_show_form(step_id="security", data_schema=schema)

    # ----------------------------------------------------------------- rules
    async def async_step_approvals(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            user_input[CONF_APPROVAL_MASS] = int(user_input.get(CONF_APPROVAL_MASS, 0) or 0)
            user_input[CONF_APPROVAL_TIMEOUT] = int(
                user_input.get(CONF_APPROVAL_TIMEOUT, DEFAULT_APPROVAL_TIMEOUT) or 1
            )
            user_input[CONF_APPROVAL_NOTIFY] = str(user_input.get(CONF_APPROVAL_NOTIFY) or "").removeprefix("notify.")
            user_input[CONF_SEND_DELAY] = int(user_input.get(CONF_SEND_DELAY, 0) or 0)
            return self._save(user_input)
        opts = self.config_entry.options
        notify_services = sorted(self.hass.services.async_services().get("notify", {}))
        current = opts.get(CONF_APPROVAL_NOTIFY) or ""
        options = [{"value": "", "label": "–"}] + [{"value": n, "label": f"notify.{n}"} for n in notify_services]
        if current and current not in notify_services:
            options.append({"value": current, "label": f"notify.{current}"})
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_APPROVAL_SEND, default=opts.get(CONF_APPROVAL_SEND, DEFAULT_APPROVAL_SEND)
                ): BooleanSelector(),
                vol.Required(
                    CONF_APPROVAL_DELETE, default=opts.get(CONF_APPROVAL_DELETE, DEFAULT_APPROVAL_DELETE)
                ): BooleanSelector(),
                vol.Required(
                    CONF_APPROVAL_MASS, default=opts.get(CONF_APPROVAL_MASS, DEFAULT_APPROVAL_MASS)
                ): NumberSelector(NumberSelectorConfig(min=0, max=10000, step=1, mode=NumberSelectorMode.BOX)),
                vol.Optional(CONF_APPROVAL_NOTIFY, description={"suggested_value": current}): SelectSelector(
                    SelectSelectorConfig(options=options, custom_value=True, mode=SelectSelectorMode.DROPDOWN)
                ),
                vol.Required(
                    CONF_APPROVAL_TIMEOUT, default=opts.get(CONF_APPROVAL_TIMEOUT, DEFAULT_APPROVAL_TIMEOUT)
                ): NumberSelector(NumberSelectorConfig(min=1, max=1440, step=1, mode=NumberSelectorMode.BOX)),
                vol.Required(CONF_SEND_DELAY, default=opts.get(CONF_SEND_DELAY, DEFAULT_SEND_DELAY)): NumberSelector(
                    NumberSelectorConfig(
                        min=0, max=MAX_SEND_DELAY, step=5, mode=NumberSelectorMode.BOX, unit_of_measurement="s"
                    )
                ),
            }
        )
        return self.async_show_form(step_id="approvals", data_schema=schema)
