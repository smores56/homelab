"""The RFC 9661 Sieve routes, protected names and lifecycle refusals."""

from __future__ import annotations

import pytest
from homelab.agent_jmap.jmap import CORE_CAPABILITY, SIEVE_CAPABILITY
from jmap_fixture import FakeTransport, ServerHarness, expected_basic

PROTECTED = ("human-rules", "managed")


def test_list_scripts_returns_id_name_and_active_only() -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", "/sieve/scripts")
        assert result.status == 200
        assert result.body == [
            {"id": "s-main", "name": "main", "isActive": True},
            {"id": "s-human", "name": "human-rules", "isActive": False},
            {"id": "s-managed", "name": "managed", "isActive": False},
            {"id": "s-agent", "name": "agent-rules", "isActive": False},
        ]
        args, using = harness.transport.api_bodies("SieveScript/get")[0]
        assert args == {"accountId": "acct-1"}
        assert using == [CORE_CAPABILITY, SIEVE_CAPABILITY]
        assert all(
            call["headers"]["Authorization"] == expected_basic() for call in harness.transport.calls
        )


def test_missing_sieve_capability_is_a_4xx_without_api_call() -> None:
    transport = FakeTransport()
    del transport.session_payload["capabilities"][SIEVE_CAPABILITY]
    with ServerHarness(transport) as harness:
        result = harness.request("GET", "/sieve/scripts")
    assert result.status == 400
    assert "Sieve" in result.body["error"]["message"]
    assert transport.api_bodies("SieveScript/get") == []


def test_get_script_downloads_blob_source() -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", "/sieve/scripts/agent-rules")
        assert result.status == 200
        assert result.body == {
            "id": "s-agent",
            "name": "agent-rules",
            "isActive": False,
            "script": "keep;\n",
        }
        assert harness.transport.api_bodies("SieveScript/get")[0][0] == {"accountId": "acct-1"}
        download_calls = [
            call for call in harness.transport.calls if "/jmap/download/" in call["url"]
        ]
        assert len(download_calls) == 1
        download = download_calls[0]
        assert download["method"] == "GET"
        assert download["url"].startswith(
            "https://mail.thundermail.com/jmap/download/acct-1/b-agent/agent-rules.sieve"
        )
        assert "type=application%2Fsieve" in download["url"]
        assert download["headers"]["Authorization"] == expected_basic()


def test_get_script_falls_back_to_blob_get_without_download_url() -> None:
    transport = FakeTransport()
    del transport.session_payload["downloadUrl"]
    with ServerHarness(transport) as harness:
        result = harness.request("GET", "/sieve/scripts/agent-rules")
    assert result.status == 200
    assert result.body["script"] == "keep;\n"
    args, using = transport.api_bodies("Blob/get")[0]
    assert args == {
        "accountId": "acct-1",
        "ids": ["b-agent"],
        "properties": ["data:asText", "size"],
    }
    assert using == [CORE_CAPABILITY, "urn:ietf:params:jmap:blob"]


@pytest.mark.parametrize("name", PROTECTED)
def test_protected_scripts_can_be_listed_and_read(name: str) -> None:
    with ServerHarness() as harness:
        result = harness.request("GET", f"/sieve/scripts/{name}")
        assert result.status == 200
        assert result.body["name"] == name
        assert isinstance(result.body["script"], str)


def test_get_script_refuses_missing_duplicate_and_non_utf8_source() -> None:
    transport = FakeTransport()
    transport.scripts.append(
        {"id": "s-dup", "name": "agent-rules", "isActive": False, "blobId": "b-agent"}
    )
    with ServerHarness(transport) as harness:
        duplicate = harness.request("GET", "/sieve/scripts/agent-rules")
        assert duplicate.status == 409
        missing = harness.request("GET", "/sieve/scripts/nope")
        assert missing.status == 404
    assert not any("/jmap/download/" in call["url"] for call in transport.calls)

    transport = FakeTransport()
    transport.blob_data["b-agent"] = b"\xff\xfe"
    with ServerHarness(transport) as harness:
        invalid = harness.request("GET", "/sieve/scripts/agent-rules")
        assert invalid.status == 502


def test_validate_uploads_blob_then_calls_validate_without_storing() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/sieve/validate", body={"script": "keep;\n"})
        assert result.status == 200
        assert result.body == {"valid": True}
        upload = next(call for call in transport.calls if "/jmap/upload/" in call["url"])
        assert upload["method"] == "POST"
        assert upload["url"] == "https://mail.thundermail.com/jmap/upload/acct-1/"
        assert upload["headers"]["Content-Type"] == "application/sieve"
        assert upload["headers"]["Authorization"] == expected_basic()
        assert upload["body"] == b"keep;\n"
        args, using = transport.api_bodies("SieveScript/validate")[0]
        assert args == {"accountId": "acct-1", "blobId": "b-upload-1"}
        assert using == [CORE_CAPABILITY, SIEVE_CAPABILITY]
        assert transport.api_bodies("SieveScript/set") == []


def test_validate_returns_invalid_sieve_description_without_storing() -> None:
    transport = FakeTransport()
    transport.api_hook = lambda method, arguments, using: (
        "SieveScript/validate",
        {"error": {"type": "invalidSieve", "description": "line 1: syntax error"}},
    )
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/sieve/validate", body={"script": "if true {"})
    assert result.status == 200
    assert result.body == {
        "valid": False,
        "error": {"type": "invalidSieve", "description": "line 1: syntax error"},
    }
    assert transport.api_bodies("SieveScript/set") == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"script": ""},
        {"script": "   \n"},
        {"script": 4},
        {"script": "keep;\n", "extra": 1},
    ],
)
def test_validate_and_put_reject_empty_or_unknown_fields(body: dict[str, object]) -> None:
    with ServerHarness() as harness:
        assert harness.request("POST", "/sieve/validate", body=body).status == 400
        assert harness.request("PUT", "/sieve/scripts/agent-rules", body=body).status == 400
        assert harness.transport.calls == []


def test_put_creates_script_by_uploading_blob() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "PUT", "/sieve/scripts/new-rules", body={"script": 'require "fileinto";\n'}
        )
        assert result.status == 200
        assert result.body == {"id": "s-new-1", "name": "new-rules", "isActive": False}
        args, using = transport.api_bodies("SieveScript/set")[0]
        assert args == {
            "accountId": "acct-1",
            "create": {"new": {"name": "new-rules", "blobId": "b-upload-1"}},
        }
        assert using == [CORE_CAPABILITY, SIEVE_CAPABILITY]
        created = next(item for item in transport.scripts if item["id"] == "s-new-1")
        assert created["name"] == "new-rules"
        assert transport.blob_data["b-upload-1"] == b'require "fileinto";\n'


def test_put_updates_existing_script_with_new_blob() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request(
            "PUT", "/sieve/scripts/agent-rules", body={"script": 'fileinto "Projects";\n'}
        )
        assert result.status == 200
        assert result.body == {"id": "s-agent", "name": "agent-rules", "isActive": False}
        args, _using = transport.api_bodies("SieveScript/set")[0]
        assert args == {
            "accountId": "acct-1",
            "update": {"s-agent": {"blobId": "b-upload-1"}},
        }
        updated = next(item for item in transport.scripts if item["id"] == "s-agent")
        assert updated["blobId"] == "b-upload-1"


def test_put_surfaces_invalid_sieve_from_provider() -> None:
    transport = FakeTransport()

    def refuse_set(method: str, arguments: dict, using: list[str]):
        if method != "SieveScript/set":
            return None
        return (
            "SieveScript/set",
            {
                "accountId": "acct-1",
                "notCreated": {"new": {"type": "invalidSieve", "description": "unknown command"}},
            },
        )

    transport.api_hook = refuse_set
    with ServerHarness(transport) as harness:
        result = harness.request("PUT", "/sieve/scripts/new-rules", body={"script": "bogus;\n"})
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert "invalidSieve: unknown command" in result.body["error"]["message"]
    assert not any(item["name"] == "new-rules" for item in transport.scripts)


@pytest.mark.parametrize("name", PROTECTED)
def test_protected_names_refuse_put_activate_and_delete(name: str) -> None:
    with ServerHarness() as harness:
        put = harness.request("PUT", f"/sieve/scripts/{name}", body={"script": "keep;\n"})
        assert put.status == 403
        activate = harness.request("POST", f"/sieve/scripts/{name}/activate")
        assert activate.status == 403
        delete = harness.request("DELETE", f"/sieve/scripts/{name}")
        assert delete.status == 403
        assert harness.transport.calls == []


def test_put_refuses_duplicate_provider_names_before_upload() -> None:
    transport = FakeTransport()
    transport.scripts.append(
        {"id": "s-dup", "name": "agent-rules", "isActive": False, "blobId": "b-agent"}
    )
    with ServerHarness(transport) as harness:
        result = harness.request("PUT", "/sieve/scripts/agent-rules", body={"script": "keep;\n"})
    assert result.status == 409
    assert not any("/jmap/upload/" in call["url"] for call in transport.calls)


def test_activate_uses_on_success_activate_script() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/sieve/scripts/agent-rules/activate")
        assert result.status == 200
        assert result.body == {"id": "s-agent", "name": "agent-rules", "isActive": True}
        args, using = transport.api_bodies("SieveScript/set")[0]
        assert args == {"accountId": "acct-1", "onSuccessActivateScript": "s-agent"}
        assert using == [CORE_CAPABILITY, SIEVE_CAPABILITY]
        assert next(s for s in transport.scripts if s["id"] == "s-agent")["isActive"] is True
        assert next(s for s in transport.scripts if s["id"] == "s-main")["isActive"] is False


def test_activate_missing_script_is_404_without_set() -> None:
    with ServerHarness() as harness:
        result = harness.request("POST", "/sieve/scripts/nope/activate")
        assert result.status == 404
        assert harness.transport.api_bodies("SieveScript/set") == []


def test_deactivate_uses_on_success_deactivate_script() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/sieve/scripts/deactivate", body={})
        assert result.status == 200
        assert result.body == {"deactivated": "main"}
        args, _using = transport.api_bodies("SieveScript/set")[0]
        assert args == {"accountId": "acct-1", "onSuccessDeactivateScript": True}
        assert not any(script["isActive"] for script in transport.scripts)


def test_deactivate_refuses_when_active_script_is_protected() -> None:
    transport = FakeTransport()
    for script in transport.scripts:
        script["isActive"] = script["name"] == "human-rules"
    with ServerHarness(transport) as harness:
        result = harness.request("POST", "/sieve/scripts/deactivate", body={})
        assert result.status == 403
        assert transport.api_bodies("SieveScript/set") == []
        assert next(s for s in transport.scripts if s["name"] == "human-rules")["isActive"] is True


def test_deactivate_rejects_non_empty_body_before_upstream() -> None:
    with ServerHarness() as harness:
        for body in ({"unexpected": True}, b"not json", ["x"]):
            result = harness.request("POST", "/sieve/scripts/deactivate", body=body)
            assert result.status == 400
        assert harness.transport.calls == []


def test_delete_destroys_inactive_script() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/sieve/scripts/agent-rules")
        assert result.status == 200
        assert result.body == {"deleted": "agent-rules"}
        args, using = transport.api_bodies("SieveScript/set")[0]
        assert args == {"accountId": "acct-1", "destroy": ["s-agent"]}
        assert using == [CORE_CAPABILITY, SIEVE_CAPABILITY]
        assert not any(script["name"] == "agent-rules" for script in transport.scripts)


def test_delete_refuses_active_script_before_set() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/sieve/scripts/main")
    assert result.status == 409
    assert "sieveIsActive" in result.body["error"]["message"]
    assert transport.api_bodies("SieveScript/set") == []


def test_delete_maps_provider_sieve_is_active_error_to_4xx() -> None:
    transport = FakeTransport()

    def refuse(method: str, arguments: dict, using: list[str]):
        if method == "SieveScript/set":
            return (
                "SieveScript/set",
                {
                    "accountId": "acct-1",
                    "notDestroyed": {
                        "s-agent": {
                            "type": "sieveIsActive",
                            "description": "script is active",
                        }
                    },
                },
            )
        return None

    transport.api_hook = refuse
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/sieve/scripts/agent-rules")
    assert result.status == 400
    assert result.body["error"]["code"] == 400
    assert "sieveIsActive: script is active" in result.body["error"]["message"]
    assert any(script["name"] == "agent-rules" for script in transport.scripts)


def test_delete_missing_script_is_404_without_set() -> None:
    transport = FakeTransport()
    with ServerHarness(transport) as harness:
        result = harness.request("DELETE", "/sieve/scripts/nope")
    assert result.status == 404
    assert transport.api_bodies("SieveScript/set") == []
