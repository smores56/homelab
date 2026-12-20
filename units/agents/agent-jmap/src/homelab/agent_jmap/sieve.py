"""Sieve script operations over JMAP RFC 9661 SieveScript methods."""

from __future__ import annotations

from typing import Any

from .jmap import (
    SIEVE_CAPABILITY,
    JMAPClient,
    RequestError,
    Session,
    UpstreamError,
    raise_set_errors,
)

PROTECTED_NAMES = frozenset({"human-rules", "managed"})
SCRIPT_FIELDS = frozenset({"script"})
PUBLIC_FIELDS = ("id", "name", "isActive")


def _has_control(text: str) -> bool:
    return any(
        ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F or char in "\u2028\u2029" for char in text
    )


def _validate_name(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RequestError("script name must be a non-empty string", 400)
    if value != value.strip():
        raise RequestError("script name must not have surrounding whitespace", 400)
    if _has_control(value):
        raise RequestError("script name contains a control character", 400)
    return value


def _ensure_writable(name: str) -> None:
    _validate_name(name)
    if name in PROTECTED_NAMES:
        raise RequestError(f"Sieve script is read-only: {name}", 403)


def _object(body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise RequestError("request body must be a JSON object", 400)
    return body


def _script_text(body: Any) -> str:
    parsed = _object(body)
    unknown = sorted(set(parsed) - SCRIPT_FIELDS)
    if unknown:
        raise RequestError(f"unknown request field: {', '.join(unknown)}", 400)
    script = parsed.get("script")
    if not isinstance(script, str) or not script.strip():
        raise RequestError("script must not be empty", 400)
    try:
        script.encode("utf-8")
    except UnicodeEncodeError:
        raise RequestError("script must be valid UTF-8 text", 400) from None
    return script


def _normalize_script(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise UpstreamError("Thundermail SieveScript/get returned a malformed script", 502)
    script_id = raw.get("id")
    name = raw.get("name")
    blob_id = raw.get("blobId")
    if not isinstance(script_id, str) or not script_id:
        raise UpstreamError("Thundermail SieveScript/get returned a script without an id", 502)
    if not isinstance(name, str) or not name:
        raise UpstreamError("Thundermail SieveScript/get returned a script without a name", 502)
    return {
        "id": script_id,
        "name": name,
        "isActive": bool(raw.get("isActive", False)),
        "blobId": blob_id if isinstance(blob_id, str) and blob_id else None,
    }


def _scripts(
    client: JMAPClient, session: Session, password: str, account: str
) -> list[dict[str, Any]]:
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/get",
        {"accountId": account},
    )
    listed = response.get("list")
    if not isinstance(listed, list):
        raise UpstreamError("Thundermail SieveScript/get returned no list", 502)
    return [_normalize_script(item) for item in listed]


def _find(scripts: list[dict[str, Any]], name: str) -> dict[str, Any]:
    matches = [script for script in scripts if script["name"] == name]
    if not matches:
        raise RequestError(f"no such Sieve script: {name}", 404)
    if len(matches) > 1:
        raise RequestError(f"multiple Sieve scripts share the name: {name}", 409)
    return matches[0]


def _script_source(
    client: JMAPClient,
    session: Session,
    password: str,
    account: str,
    script: dict[str, Any],
) -> str:
    blob_id = script["blobId"]
    if blob_id is None:
        raise UpstreamError("Thundermail SieveScript/get returned no blobId", 502)
    if session.download_url is not None:
        raw = client.download_blob(
            session,
            password,
            account,
            blob_id,
            name=f"{script['name']}.sieve",
            content_type="application/sieve",
        )
    else:
        item = client.blob_get(session, password, account, blob_id, as_text=True)
        text = item.get("data:asText")
        if not isinstance(text, str):
            raise UpstreamError("Thundermail Blob/get returned no script text", 502)
        return text
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise UpstreamError("Thundermail Sieve script is not valid UTF-8", 502) from None


def list_scripts(client: JMAPClient, password: str) -> list[dict[str, Any]]:
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    return [{key: script[key] for key in PUBLIC_FIELDS} for script in scripts]


def get_script(client: JMAPClient, password: str, name: str) -> dict[str, Any]:
    name = _validate_name(name)
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    target = _find(scripts, name)
    text = _script_source(client, session, password, account, target)
    return {
        "id": target["id"],
        "name": target["name"],
        "isActive": target["isActive"],
        "script": text,
    }


def validate_script(client: JMAPClient, password: str, body: Any) -> dict[str, Any]:
    script = _script_text(body)
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    blob_id = client.upload_blob(
        session, password, account, script.encode("utf-8"), "application/sieve"
    )
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/validate",
        {"accountId": account, "blobId": blob_id},
    )
    error = response.get("error")
    if error is None:
        return {"valid": True}
    if not isinstance(error, dict):
        raise UpstreamError("Thundermail SieveScript/validate returned a malformed error", 502)
    error_type = error.get("type")
    description = error.get("description")
    return {
        "valid": False,
        "error": {
            "type": error_type if isinstance(error_type, str) and error_type else "invalidSieve",
            "description": description if isinstance(description, str) else "",
        },
    }


def put_script(client: JMAPClient, password: str, name: str, body: Any) -> dict[str, Any]:
    _ensure_writable(name)
    script = _script_text(body)
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    matches = [item for item in scripts if item["name"] == name]
    if len(matches) > 1:
        raise RequestError(f"multiple Sieve scripts share the name: {name}", 409)
    existing = matches[0] if matches else None
    blob_id = client.upload_blob(
        session, password, account, script.encode("utf-8"), "application/sieve"
    )
    arguments: dict[str, Any] = {"accountId": account}
    if existing is not None:
        arguments["update"] = {existing["id"]: {"blobId": blob_id}}
    else:
        arguments["create"] = {"new": {"name": name, "blobId": blob_id}}
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/set",
        arguments,
    )
    raise_set_errors(response)
    if existing is not None:
        updated = response.get("updated")
        entry = updated.get(existing["id"]) if isinstance(updated, dict) else None
        active = existing["isActive"]
        if isinstance(entry, dict) and "isActive" in entry:
            active = bool(entry["isActive"])
        return {"id": existing["id"], "name": name, "isActive": active}
    created = response.get("created")
    entry = created.get("new") if isinstance(created, dict) else None
    if not isinstance(entry, dict):
        raise UpstreamError("Thundermail SieveScript/set created no script", 502)
    script_id = entry.get("id")
    if not isinstance(script_id, str) or not script_id:
        raise UpstreamError("Thundermail SieveScript/set created a script without an id", 502)
    return {
        "id": script_id,
        "name": name,
        "isActive": bool(entry.get("isActive", False)),
    }


def activate_script(client: JMAPClient, password: str, name: str) -> dict[str, Any]:
    _ensure_writable(name)
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    target = _find(scripts, name)
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/set",
        {"accountId": account, "onSuccessActivateScript": target["id"]},
    )
    raise_set_errors(response)
    return {"id": target["id"], "name": target["name"], "isActive": True}


def deactivate_script(client: JMAPClient, password: str) -> dict[str, Any]:
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    active = next((script for script in scripts if script["isActive"]), None)
    if active is not None and active["name"] in PROTECTED_NAMES:
        raise RequestError(f"Sieve script is read-only: {active['name']}", 403)
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/set",
        {"accountId": account, "onSuccessDeactivateScript": True},
    )
    raise_set_errors(response)
    return {"deactivated": active["name"] if active is not None else None}


def delete_script(client: JMAPClient, password: str, name: str) -> dict[str, Any]:
    _ensure_writable(name)
    session = client.session(password)
    account = session.primary_account(SIEVE_CAPABILITY, "Sieve")
    scripts = _scripts(client, session, password, account)
    target = _find(scripts, name)
    if target["isActive"]:
        raise RequestError(
            f"Sieve script is active and cannot be deleted: {name} (sieveIsActive)",
            409,
        )
    response = client.call(
        session,
        password,
        SIEVE_CAPABILITY,
        "SieveScript/set",
        {"accountId": account, "destroy": [target["id"]]},
    )
    raise_set_errors(response)
    destroyed = response.get("destroyed")
    if not isinstance(destroyed, list) or target["id"] not in destroyed:
        raise UpstreamError("Thundermail SieveScript/set did not confirm the deletion", 502)
    return {"deleted": target["name"]}
