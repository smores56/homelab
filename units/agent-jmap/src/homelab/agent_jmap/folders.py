"""Mail folder operations over JMAP Mailbox/get and Mailbox/set."""

from __future__ import annotations

from typing import Any

from .jmap import (
    MAIL_CAPABILITY,
    JMAPClient,
    RequestError,
    Session,
    UpstreamError,
    raise_set_errors,
)

SYSTEM_ROLES = frozenset(
    {
        "all",
        "archive",
        "drafts",
        "flagged",
        "important",
        "inbox",
        "junk",
        "saved",
        "sent",
        "spam",
        "subscribed",
        "templates",
        "trash",
    }
)
SYSTEM_NAMES = frozenset(
    {
        "all",
        "archive",
        "drafts",
        "flagged",
        "inbox",
        "junk",
        "sent",
        "spam",
        "templates",
        "trash",
    }
)
FOLDER_FIELDS = frozenset({"name", "parent_id"})
RENAME_FIELDS = frozenset({"name"})
FOLDER_PROPERTIES = (
    "id",
    "name",
    "role",
    "parentId",
    "isSubscribed",
    "totalEmails",
    "unreadEmails",
)


def _has_control(text: str) -> bool:
    return any(
        ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F or char in "\u2028\u2029" for char in text
    )


def _validate_name(value: Any, field: str = "name") -> str:
    if not isinstance(value, str) or not value.strip():
        raise RequestError(f"{field} must be a non-empty string", 400)
    if value != value.strip():
        raise RequestError(f"{field} must not have surrounding whitespace", 400)
    if _has_control(value):
        raise RequestError(f"{field} contains a control character", 400)
    return value


def _validate_id(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise RequestError(f"{field} must be a non-empty string", 400)
    if _has_control(value):
        raise RequestError(f"{field} contains a control character", 400)
    return value


def _object(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise RequestError("request body must be a JSON object", 400)
    return body


def _check_fields(body: dict[str, Any], allowed: frozenset[str]) -> None:
    unknown = sorted(set(body) - allowed)
    if unknown:
        raise RequestError(f"unknown request field: {', '.join(unknown)}", 400)


def _normalize_folder(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise UpstreamError("Thundermail Mailbox/get returned a malformed mailbox", 502)
    folder_id = raw.get("id")
    if not isinstance(folder_id, str) or not folder_id:
        raise UpstreamError("Thundermail Mailbox/get returned a mailbox without an id", 502)
    name = raw.get("name")
    if not isinstance(name, str):
        raise UpstreamError("Thundermail Mailbox/get returned a mailbox without a name", 502)
    role = raw.get("role")
    parent_id = raw.get("parentId")
    total = raw.get("totalEmails", 0)
    unread = raw.get("unreadEmails", 0)

    def count(value: Any) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0

    return {
        "id": folder_id,
        "name": name,
        "role": role if isinstance(role, str) and role else None,
        "parentId": parent_id if isinstance(parent_id, str) and parent_id else None,
        "isSubscribed": bool(raw.get("isSubscribed", False)),
        "totalEmails": count(total),
        "unreadEmails": count(unread),
    }


def _list_folders(
    client: JMAPClient, session: Session, password: str, account: str
) -> list[dict[str, Any]]:
    response = client.call(
        session,
        password,
        MAIL_CAPABILITY,
        "Mailbox/get",
        {"accountId": account, "properties": list(FOLDER_PROPERTIES)},
    )
    listed = response.get("list")
    if not isinstance(listed, list):
        raise UpstreamError("Thundermail Mailbox/get returned no list", 502)
    return [_normalize_folder(item) for item in listed]


def _is_system(folder: dict[str, Any]) -> bool:
    role = folder.get("role")
    if isinstance(role, str) and role.lower() in SYSTEM_ROLES:
        return True
    return folder["name"].lower() in SYSTEM_NAMES


def _find(folders: list[dict[str, Any]], folder_id: str) -> dict[str, Any]:
    for folder in folders:
        if folder["id"] == folder_id:
            return folder
    raise RequestError(f"no such mail folder: {folder_id}", 404)


def list_folders(client: JMAPClient, password: str) -> list[dict[str, Any]]:
    session = client.session(password)
    account = session.primary_account(MAIL_CAPABILITY, "mail")
    return _list_folders(client, session, password, account)


def create_folder(client: JMAPClient, password: str, body: Any) -> dict[str, Any]:
    parsed = _object(body)
    _check_fields(parsed, FOLDER_FIELDS)
    name = _validate_name(parsed.get("name"))
    parent_raw = parsed.get("parent_id")
    parent_id = None if parent_raw is None else _validate_id(parent_raw, "parent_id")
    session = client.session(password)
    account = session.primary_account(MAIL_CAPABILITY, "mail")
    mailbox: dict[str, Any] = {"name": name}
    if parent_id is not None:
        mailbox["parentId"] = parent_id
    response = client.call(
        session,
        password,
        MAIL_CAPABILITY,
        "Mailbox/set",
        {"accountId": account, "create": {"new": mailbox}},
    )
    raise_set_errors(response)
    created = response.get("created")
    entry = created.get("new") if isinstance(created, dict) else None
    if not isinstance(entry, dict):
        raise UpstreamError("Thundermail Mailbox/set created no mailbox", 502)
    folder_id = entry.get("id")
    if not isinstance(folder_id, str) or not folder_id:
        raise UpstreamError("Thundermail Mailbox/set created a mailbox without an id", 502)
    result = _normalize_folder(
        {
            "id": folder_id,
            "name": entry.get("name", name),
            "role": entry.get("role"),
            "parentId": entry.get("parentId", parent_id),
            "isSubscribed": entry.get("isSubscribed", False),
            "totalEmails": entry.get("totalEmails", 0),
            "unreadEmails": entry.get("unreadEmails", 0),
        }
    )
    return result


def rename_folder(client: JMAPClient, password: str, folder_id: str, body: Any) -> dict[str, Any]:
    folder_id = _validate_id(folder_id, "folder id")
    parsed = _object(body)
    _check_fields(parsed, RENAME_FIELDS)
    name = _validate_name(parsed.get("name"))
    session = client.session(password)
    account = session.primary_account(MAIL_CAPABILITY, "mail")
    folders = _list_folders(client, session, password, account)
    target = _find(folders, folder_id)
    if _is_system(target):
        raise RequestError(f"cannot rename a system or role mail folder: {target['name']}", 403)
    response = client.call(
        session,
        password,
        MAIL_CAPABILITY,
        "Mailbox/set",
        {"accountId": account, "update": {folder_id: {"name": name}}},
    )
    raise_set_errors(response)
    result = dict(target)
    result["name"] = name
    return result


def delete_folder(client: JMAPClient, password: str, folder_id: str) -> dict[str, Any]:
    folder_id = _validate_id(folder_id, "folder id")
    session = client.session(password)
    account = session.primary_account(MAIL_CAPABILITY, "mail")
    folders = _list_folders(client, session, password, account)
    target = _find(folders, folder_id)
    if _is_system(target):
        raise RequestError(f"cannot delete a system or role mail folder: {target['name']}", 403)
    children = [folder for folder in folders if folder["parentId"] == folder_id]
    if children:
        raise RequestError(
            f"mail folder still has {len(children)} child folder(s): {target['name']}",
            409,
        )
    if target["totalEmails"] > 0:
        raise RequestError(
            f"mail folder still has {target['totalEmails']} message(s): {target['name']}",
            409,
        )
    response = client.call(
        session,
        password,
        MAIL_CAPABILITY,
        "Mailbox/set",
        {
            "accountId": account,
            "destroy": [folder_id],
            "onDestroyRemoveEmails": False,
        },
    )
    raise_set_errors(response)
    destroyed = response.get("destroyed")
    if not isinstance(destroyed, list) or folder_id not in destroyed:
        raise UpstreamError("Thundermail Mailbox/set did not confirm the deletion", 502)
    return {"deleted": folder_id}
