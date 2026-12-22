"""reboot-report joins image publishes, boot paths, restart records, and issues."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "units" / "tooling" / "src"

STUB_GH = """\
#!__PYTHON__
import json
import os
import sys
from pathlib import Path

state = Path(os.environ["GH_FIXTURES"])
args = sys.argv[1:]
with (state / "calls").open("a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\\n")
actor = os.environ.get("GH_ACTOR", "stub-actor")
if args[:2] == ["api", "user"]:
    print(actor)
    sys.exit(0)
if args[:2] == ["run", "list"]:
    sys.stdout.write((state / "run-list.json").read_text(encoding="utf-8"))
    sys.exit(0)
if args[:2] == ["run", "view"]:
    sys.stdout.write((state / f"jobs-{args[2]}.json").read_text(encoding="utf-8"))
    sys.exit(0)
if args[:2] == ["issue", "list"]:
    sys.stdout.write((state / "issues.json").read_text(encoding="utf-8"))
    sys.exit(0)
if args[:2] == ["issue", "create"]:
    title = args[args.index("--title") + 1]
    body = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
    issues = json.loads((state / "issues.json").read_text(encoding="utf-8"))
    number = len(issues) + 1
    issues.append(
        {"number": number, "title": title, "body": body, "author": {"login": actor}}
    )
    (state / "issues.json").write_text(json.dumps(issues), encoding="utf-8")
    print(f"https://example.invalid/issues/{number}")
    sys.exit(0)
if args[:2] == ["issue", "edit"]:
    number = int(args[2])
    body = Path(args[args.index("--body-file") + 1]).read_text(encoding="utf-8")
    issues = json.loads((state / "issues.json").read_text(encoding="utf-8"))
    for issue in issues:
        if issue["number"] == number:
            issue["body"] = body
    (state / "issues.json").write_text(json.dumps(issues), encoding="utf-8")
    sys.exit(0)
if args[:2] == ["issue", "close"]:
    number = int(args[2])
    issues = json.loads((state / "issues.json").read_text(encoding="utf-8"))
    issues = [issue for issue in issues if issue["number"] != number]
    (state / "issues.json").write_text(json.dumps(issues), encoding="utf-8")
    sys.exit(0)
print(f"gh stub: unhandled: {' '.join(args)}", file=sys.stderr)
sys.exit(2)
"""


def git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


class Fixture:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.today = datetime.now(UTC).date().isoformat()
        parsed = date.fromisoformat(self.today)
        self.monday = (parsed - timedelta(days=parsed.weekday())).isoformat()
        self.repo = tmp_path / "repo"
        self.state = tmp_path / "gh"
        self.bin = tmp_path / "bin"
        self.state.mkdir()
        self.bin.mkdir()
        self._make_repo()
        self.write_runs(full=True)
        (self.state / "issues.json").write_text("[]\n", encoding="utf-8")
        (self.state / "calls").write_text("", encoding="utf-8")
        stub = self.bin / "gh"
        stub.write_text(STUB_GH.replace("__PYTHON__", sys.executable), encoding="utf-8")
        stub.chmod(0o755)
        self.env = os.environ.copy()
        self.env.pop("GITHUB_OUTPUT", None)
        self.env["PYTHONPATH"] = str(SRC)
        self.env["PATH"] = f"{self.bin}:{os.environ['PATH']}"
        self.env["GH_FIXTURES"] = str(self.state)

    def _commit_change(self, *files: str) -> str:
        self.n += 1
        for name in files:
            path = self.repo / name
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"change {self.n}\n")
        git(self.repo, "add", "-A")
        git(
            self.repo,
            "-c",
            "user.email=a@b",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            f"change {self.n}",
        )
        return git(self.repo, "rev-parse", "HEAD")

    def _make_repo(self) -> None:
        self.n = 0
        repo = self.repo
        for directory in (
            "units/hosts/laptop/image",
            "units/hosts/laptop/state/rootfs/etc",
            "units/hosts/laptop/state/sysext/units",
            ".github/workflows",
            "docs",
        ):
            (repo / directory).mkdir(parents=True, exist_ok=True)
        (repo / "units/hosts/laptop/image/fragments").mkdir(parents=True, exist_ok=True)
        (repo / "units/hosts/laptop/image/modules.txt").write_text(
            "core-boot\nsysext-support\n", encoding="utf-8"
        )
        (repo / "units/hosts/laptop/image/fragments/host.Containerfile").write_text(
            "FROM scratch\nCOPY units/hosts/laptop/state/rootfs/ /\n", encoding="utf-8"
        )
        modules = repo / "units/platform/state/modules"
        for module in ("core-boot", "sysext-support"):
            (modules / module).mkdir(parents=True)
            (modules / module / "module.toml").write_text(
                f'name = "{module}"\nrequires = []\ninputs = []\n', encoding="utf-8"
            )
        (modules / "Containerfile.in").write_text("{{HOST_FRAGMENT}}\n", encoding="utf-8")
        (repo / "units/hosts/laptop/image/fragments/inputs.toml").write_text(
            'paths = ["units/hosts/laptop/state/rootfs/**"]\n', encoding="utf-8"
        )
        (repo / "units/hosts/laptop/state/sysext/payload.tsv").write_text(
            "# fixture payload\n"
            "units/hosts/laptop/state/sysext/units/x.container\t/usr/lib/systemd/user/x.container\n",
            encoding="utf-8",
        )
        for name in ("publish", "publish-sysext"):
            (repo / f".github/workflows/{name}.yml").write_text(
                "name: publish\n",
                encoding="utf-8",
            )
        (repo / ".github/workflows/publish-bootc.yml").write_text(
            "name: publish-bootc\non:\n  workflow_call:\n"
            "jobs:\n  publish:\n    name: build, push, sign, verify\n",
            encoding="utf-8",
        )
        for name in (
            "units/hosts/laptop/state/rootfs/etc/profile",
            "units/hosts/laptop/state/sysext/units/x.container",
            "docs/note.md",
        ):
            (repo / name).write_text("base\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        git(repo, "add", "-A")
        git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base")
        self.neither_sha = self._commit_change("docs/note.md")
        self.boot_sha = self._commit_change("units/hosts/laptop/state/rootfs/etc/profile")
        self.runtime_sha = self._commit_change("units/hosts/laptop/state/sysext/units/x.container")
        self.both_sha = self._commit_change(
            "units/hosts/laptop/state/rootfs/etc/profile",
            "units/hosts/laptop/state/sysext/units/x.container",
        )

    def _run_entry(
        self,
        run_id: int,
        sha: str,
        attempt: int,
        conclusion: str,
        at: str,
        event: str = "push",
    ) -> dict[str, object]:
        return {
            "attempt": attempt,
            "conclusion": conclusion,
            "createdAt": at,
            "databaseId": run_id,
            "event": event,
            "headSha": sha,
            "url": f"https://example.invalid/runs/{run_id}",
        }

    def write_runs(self, *, full: bool) -> None:
        at = f"{self.today}T09:00:00Z"
        entries = [
            self._run_entry(101, self.both_sha, 1, "success", at),
            self._run_entry(102, self.boot_sha, 1, "success", at),
            self._run_entry(108, self.boot_sha, 2, "success", at),
            self._run_entry(109, self.both_sha, 1, "failure", at),
            self._run_entry(105, self.both_sha, 2, "success", at),
        ]
        if full:
            entries.extend(
                [
                    self._run_entry(103, self.runtime_sha, 1, "success", at),
                    self._run_entry(106, self.neither_sha, 1, "success", at, "workflow_dispatch"),
                ]
            )
        (self.state / "run-list.json").write_text(json.dumps(entries), encoding="utf-8")
        for run_id, conclusion in (
            (101, "skipped"),
            (102, "success"),
            (103, "success"),
            (105, "success"),
            (106, "success"),
            (108, "success"),
            (109, "failure"),
        ):
            name = "host laptop / build, push, sign, verify"
            (self.state / f"jobs-{run_id}.json").write_text(
                json.dumps(
                    {
                        "jobs": [
                            {"name": "plan affected artifacts", "conclusion": "success"},
                            {"name": name, "conclusion": conclusion},
                        ]
                    }
                ),
                encoding="utf-8",
            )

    def run(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        full_env = self.env.copy()
        if env:
            full_env.update(env)
        return subprocess.run(
            [sys.executable, "-m", "homelab.tooling.cli", "reboot-report", *args],
            cwd=self.repo,
            env=full_env,
            text=True,
            capture_output=True,
            check=False,
        )

    def calls(self) -> str:
        return (self.state / "calls").read_text(encoding="utf-8")

    def issues(self) -> list[dict[str, object]]:
        return json.loads((self.state / "issues.json").read_text(encoding="utf-8"))


def count_call(calls: str, prefix: str) -> int:
    return sum(1 for line in calls.splitlines() if line.startswith(prefix))


def test_report_names_publishes_and_no_boot_paths(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    proc = fixture.run("--since", fixture.today, "--host", "laptop")
    assert proc.returncode == 0, proc.stderr
    assert "reboot-report: 4 publish(es), 2 with no boot path" in proc.stdout
    assert f"{fixture.runtime_sha[:8]}\t{fixture.today}\tlaptop\t-\tunknown\t" in proc.stdout
    assert f"{fixture.neither_sha[:8]}\t{fixture.today}\tlaptop\t-\tunknown\t" in proc.stdout
    assert (
        f"{fixture.boot_sha[:8]}\t{fixture.today}\tlaptop\t"
        "units/hosts/laptop/state/rootfs/etc/profile\tunknown\t"
    ) in proc.stdout
    assert "/runs/101" not in proc.stdout
    assert "/runs/109" not in proc.stdout
    assert "commit\tdate\thost\tboot path\trestart\trun" in proc.stdout


def test_json_report_has_boot_and_runtime_lists(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    proc = fixture.run("--since", fixture.today, "--host", "laptop", "--json")
    assert proc.returncode == 0, proc.stderr
    rows = json.loads(proc.stdout)
    assert len(rows) == 4
    assert sum(1 for row in rows if row["boot"] == []) == 2
    assert [row for row in rows if row["sha"] == fixture.neither_sha][0]["boot"] == []
    assert [row for row in rows if row["sha"] == fixture.boot_sha][0]["boot"] == [
        "units/hosts/laptop/state/rootfs/etc/profile"
    ]
    assert [row for row in rows if row["sha"] == fixture.runtime_sha][0]["runtime"] == [
        "units/hosts/laptop/state/sysext/units/x.container"
    ]
    assert "2 with no boot path" in proc.stderr


def test_issue_created_once_and_edited_on_rerun(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    first = fixture.run("--ensure-issue", "--since", fixture.today, "--host", "laptop")
    assert first.returncode == 0, first.stderr
    assert count_call(fixture.calls(), "issue create") == 1
    issues = fixture.issues()
    assert len(issues) == 1
    assert issues[0]["title"] == (
        f"Reboot budget: image published with no boot path (week of {fixture.monday})"
    )
    body = str(issues[0]["body"])
    assert fixture.runtime_sha[:8] in body
    assert fixture.neither_sha[:8] in body

    second = fixture.run("--ensure-issue", "--since", fixture.today, "--host", "laptop")
    assert second.returncode == 0, second.stderr
    assert count_call(fixture.calls(), "issue create") == 1
    assert count_call(fixture.calls(), "issue edit") == 1
    assert len(fixture.issues()) == 1


def test_issue_opened_by_another_author_is_left_alone(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    title = f"Reboot budget: image published with no boot path (week of {fixture.monday})"
    (fixture.state / "issues.json").write_text(
        json.dumps(
            [
                {
                    "number": 7,
                    "title": title,
                    "author": {"login": "someone-else"},
                    "body": "theirs",
                }
            ]
        ),
        encoding="utf-8",
    )
    proc = fixture.run("--ensure-issue", "--since", fixture.today, "--host", "laptop")
    assert proc.returncode == 0, proc.stderr
    assert count_call(fixture.calls(), "issue edit") == 0
    assert count_call(fixture.calls(), "issue close") == 0
    assert count_call(fixture.calls(), "issue create") == 1
    issues = fixture.issues()
    assert [issue for issue in issues if issue["number"] == 7][0]["body"] == "theirs"


def test_restart_record_is_joined_by_window_and_absence_is_unknown(
    tmp_path: Path,
) -> None:
    fixture = Fixture(tmp_path)
    restarts = tmp_path / "restarts.tsv"
    restarts.write_text(f"{fixture.today}T09:00:00Z\tsoft\n", encoding="utf-8")
    proc = fixture.run(
        "--since",
        fixture.today,
        "--host",
        "laptop",
        "--restarts",
        str(restarts),
    )
    assert proc.returncode == 0, proc.stderr
    assert "units/hosts/laptop/state/rootfs/etc/profile\tsoft\t" in proc.stdout
    assert "\tunknown\t" not in proc.stdout

    restarts.write_text(f"{fixture.today}T09:00:00Z\tfull\n", encoding="utf-8")
    full = fixture.run(
        "--since",
        fixture.today,
        "--host",
        "laptop",
        "--restarts",
        str(restarts),
    )
    assert full.returncode == 0
    assert "units/hosts/laptop/state/rootfs/etc/profile\tfull\t" in full.stdout

    restarts.write_text(
        f"{fixture.today}T09:00:00Z\tnone\n2020-01-01T08:00:00Z\tfull\n",
        encoding="utf-8",
    )
    unknown = fixture.run(
        "--since",
        fixture.today,
        "--host",
        "laptop",
        "--restarts",
        str(restarts),
    )
    assert unknown.returncode == 0
    assert "units/hosts/laptop/state/rootfs/etc/profile\tunknown\t" in unknown.stdout

    refused = fixture.run("--since", fixture.today, "--restarts", str(restarts))
    assert refused.returncode == 2
    assert "names one host" in refused.stderr


def test_future_since_and_other_usage_errors(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    future = fixture.run("--since", "2099-01-01", "--host", "laptop")
    assert future.returncode == 2
    assert "is in the future" in future.stderr
    exclusive = fixture.run("--ensure-issue", "--json", "--since", fixture.today)
    assert exclusive.returncode == 2
    assert "--json and --ensure-issue are exclusive" in exclusive.stderr
    bad_host = fixture.run("--since", fixture.today, "--host", "nas")
    assert bad_host.returncode == 2
    assert "unknown host: nas" in bad_host.stderr


def test_clean_week_closes_issue_instead_of_opening_another(tmp_path: Path) -> None:
    fixture = Fixture(tmp_path)
    first = fixture.run("--ensure-issue", "--since", fixture.today, "--host", "laptop")
    assert first.returncode == 0, first.stderr
    assert count_call(fixture.calls(), "issue create") == 1
    fixture.write_runs(full=False)
    clean = fixture.run("--ensure-issue", "--since", fixture.today, "--host", "laptop")
    assert clean.returncode == 0, clean.stderr
    assert count_call(fixture.calls(), "issue create") == 1
    assert count_call(fixture.calls(), "issue close") == 1
    assert fixture.issues() == []
