"""The JMAP mail folder routes and their safety guards."""

from __future__ import annotations

import pytest
from homelab.agent_jmap.jmap import (
    CORE_CAPABILITY,
    MAIL_CAPABILITY,
    SESSION_ORIGIN,
    SESSION_PATH,
)
from jmap_fixture import FakeTransport, ServerHarness, expected_bearer


def test_list_folders_returns_stable_ids_roles_parents_and_counts() -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", "/mail/folders")
        assert result.status == 200
        assert result.headers["content-type"] == "application/json"
        assert result.headers["cache-control"] == "no-store"
        folders = result.body
        assert isinstance(folders, list)
        inbox = next(folder for folder in folders if folder["id"] == "f-inbox")
        assert inbox == {
            "id": "f-inbox",
            "name": "Inbox",
            "role": "inbox",
            "parentId": None,
            "isSubscribed": True,
            "totalEmails": 4,
            "unreadEmails": 1,
        }
        child = next(folder for folder in folders if folder["id"] == "f-projects-homelab")
        assert child["parentId"] == "f-projects"
        args, using = harness.transport.api_bodies("Mailbox/get")[0]
        assert args == {
            "accountId": "acct-1",
            "properties": [
                "id",
                "name",
                "role",
                "parentId",
                "isSubscribed",
                "totalEmails",
                "unreadEmails",
            ],
        }
        assert using == [CORE_CAPABILITY, MAIL_CAPABILITY]
        assert harness.transport.calls[0]["url"] == SESSION_ORIGIN + SESSION_PATH
        assert harness.transport.calls[1]["url"] == "https://phl.api.fastmail.com/jmap/api/"
        assert all(
            call["headers"]["Authorization"] == expected_bearer()
            for call in harness.transport.calls
        )


def test_missing_mail_capability_is_a_clear_4xx_without_api_call() -> None:
    transport = FakeTransport()
    del transport.session_payload["capabilities"][MAIL_CAPABILITY]
    with ServerHarness(transport) as harness:
        result = harness.request("GET", "/mail/folders")
    assert result.status == 400
    assert "mail" in result.body["error"]["message"]
    assert harness.transport.api_bodies("Mailbox/get") == []
    assert len(harness.transport.calls) == 1


def test_create_folder_with_optional_parent() -> None:
    with ServerHarness() as harness:
        result = harness.request(
            "POST",
            "/mail/folders",
            body={"name": "New Folder", "parent_id": "f-projects"},
        )
        assert result.status == 201
        folder = result.body
        assert folder["name"] == "New Folder"
        assert folder["parentId"] == "f-projects"
        assert folder["role"] is None
        assert folder["totalEmails"] == 0
        assert folder["unreadEmails"] == 0
        args, _using = harness.transport.api_bodies("Mailbox/set")[0]
        assert args == {
            "accountId": "acct-1",
            "create": {"new": {"name": "New Folder", "parentId": "f-projects"}},
        }
        top = harness.request("POST", "/mail/folders", body={"name": "Top Level"})
        assert top.status == 201
        args, _using = harness.transport.api_bodies("Mailbox/set")[1]
        assert args == {
            "accountId": "acct-1",
            "create": {"new": {"name": "Top Level"}},
        }


@pytest.mark.parametrize(
    "body",
    [
        {"name": ""},
        {"name": "   "},
        {"name": " padded "},
        {"name": "bad\x00name"},
        {"name": "line\nbreak"},
        {"name": "del\x7fname"},
        {"name": "new\u2028line"},
        {"name": 7},
        {},
        {"name": "ok", "parent_id": ""},
        {"name": "ok", "parent_id": "bad\x01id"},
        {"name": "ok", "parent_id": 3},
        {"name": "ok", "extra": True},
    ],
)
def test_create_folder_rejects_invalid_fields_before_upstream(
    body: dict[str, object],
) -> None:
    with ServerHarness() as harness:
        result = harness.request("POST", "/mail/folders", body=body)
        assert result.status == 400
        assert result.body["error"]["code"] == 400
        assert harness.transport.calls == []


def test_create_folder_rejects_malformed_json_and_non_object() -> None:
    with ServerHarness() as harness:
        malformed = harness.request(
            "POST",
            "/mail/folders",
            body=b"{not json",
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status == 400
        assert harness.request("POST", "/mail/folders", body=["name"]).status == 400
        empty = harness.request("POST", "/mail/folders", body=b"")
        assert empty.status == 400
        assert harness.transport.calls == []


def test_rename_folder_updates_a_user_folder() -> None:
    with ServerHarness() as harness:
        result = harness.request("PATCH", "/mail/folders/f-projects", body={"name": "Renamed"})
        assert result.status == 200
        assert result.body["id"] == "f-projects"
        assert result.body["name"] == "Renamed"
        args, _using = harness.transport.api_bodies("Mailbox/set")[0]
        assert args == {
            "accountId": "acct-1",
            "update": {"f-projects": {"name": "Renamed"}},
        }


@pytest.mark.parametrize("folder_id", ["f-inbox", "f-archive", "f-custom-role"])
def test_rename_refuses_any_role_folder_including_unknown_roles_without_set(
    folder_id: str,
) -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("PATCH", f"/mail/folders/{folder_id}", body={"name": "Renamed"})
    assert result.status == 403
    assert "system or role" in result.body["error"]["message"]
    assert transport.api_bodies("Mailbox/set") == []


def test_rename_refuses_system_name_and_missing_id() -> None:
    transport = FakeTransport()
    transport.folders.append(
        {
            "id": "f-sent",
            "name": "Sent",
            "role": None,
            "parentId": None,
            "isSubscribed": False,
            "totalEmails": 0,
            "unreadEmails": 0,
        }
    )
    with ServerHarness(transport) as harness:
        assert (
            harness.request("PATCH", "/mail/folders/f-sent", body={"name": "Outbox"}).status == 403
        )
        missing = harness.request("PATCH", "/mail/folders/missing", body={"name": "Outbox"})
        assert missing.status == 404
    assert transport.api_bodies("Mailbox/set") == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": " padded "},
        {"name": "bad\x07name"},
        {"name": "ok", "extra": 1},
    ],
)
def test_rename_validation_fails_before_upstream(body: dict[str, object]) -> None:
    with ServerHarness() as harness:
        result = harness.request("PATCH", "/mail/folders/f-projects", body=body)
        assert result.status == 400
        assert harness.transport.calls == []


def test_delete_refuses_children_non_empty_and_system_folders() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        children = harness.request("DELETE", "/mail/folders/f-projects")
        assert children.status == 409
        assert "child" in children.body["error"]["message"]
        non_empty = harness.request("DELETE", "/mail/folders/f-old")
        assert non_empty.status == 409
        assert "message" in non_empty.body["error"]["message"]
        system = harness.request("DELETE", "/mail/folders/f-inbox")
        assert system.status == 403
        custom_role = harness.request("DELETE", "/mail/folders/f-custom-role")
        assert custom_role.status == 403
        assert "system or role" in custom_role.body["error"]["message"]
        missing = harness.request("DELETE", "/mail/folders/missing")
        assert missing.status == 404
    assert transport.api_bodies("Mailbox/set") == []
    assert any(folder["id"] == "f-projects" for folder in transport.folders)


def test_delete_empty_folder_sends_on_destroy_remove_emails_false() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/mail/folders/f-empty")
        assert result.status == 200
        assert result.body == {"deleted": "f-empty"}
        args, _using = transport.api_bodies("Mailbox/set")[0]
        assert args == {
            "accountId": "acct-1",
            "destroy": ["f-empty"],
            "onDestroyRemoveEmails": False,
        }
        assert args["onDestroyRemoveEmails"] is False
        assert not any(folder["id"] == "f-empty" for folder in transport.folders)
    for call in transport.calls:
        if call["method"] == "POST" and call["body"]:
            payload = call["body"].decode()
            assert '"onDestroyRemoveEmails":true' not in payload.replace(" ", "")
            assert '"onDestroyRemoveEmails": true' not in payload


def test_provider_refusal_on_delete_is_4xx_and_keeps_folder() -> None:
    transport = FakeTransport()

    def refuse(method: str, arguments: dict, using: list[str]):
        if method == "Mailbox/set":
            assert arguments["onDestroyRemoveEmails"] is False
            return (
                "Mailbox/set",
                {
                    "accountId": "acct-1",
                    "notDestroyed": {
                        "f-empty": {
                            "type": "mailboxHasChildren",
                            "description": "provider refused destroy",
                        }
                    },
                },
            )
        return None

    transport.api_hook = refuse
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/mail/folders/f-empty")
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert "mailboxHasChildren: provider refused destroy" in result.body["error"]["message"]
    assert any(folder["id"] == "f-empty" for folder in transport.folders)


def test_provider_refusal_on_create_is_4xx_json() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "Mailbox/set",
        {
            "accountId": "acct-1",
            "notCreated": {"new": {"type": "invalidProperties", "description": "duplicate name"}},
        },
    )
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/mail/folders", body={"name": "Duplicate"})
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert "invalidProperties" in result.body["error"]["message"]


def test_malformed_provider_mailbox_list_is_5xx_fault() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "Mailbox/get",
        {"accountId": "acct-1", "list": [{"name": "missing id"}], "notFound": []},
    )
    with ServerHarness(transport) as harness:
        result = harness.request("GET", "/mail/folders")
    assert result.status == 502
    assert result.body["error"]["code"] == 502
