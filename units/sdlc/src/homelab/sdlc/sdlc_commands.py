#!/usr/bin/env python3
"""sdlc - the single command surface over the state tree.

Two modules: `sdlc_check.py` is the stdlib-only checker the pre-commit hook
imports, and this file is the commands module. Nothing here reads GitHub; the
tree is the ledger.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections import namedtuple

try:
    from . import sdlc_check
except ImportError:  # direct script execution from the dotfiles shim
    import sdlc_check  # ty: ignore[import-not-found]

TERMINAL_TASK_STATUSES = ("done", "abandoned")
UNFINISHED_FEATURE_STATUSES = ("proposed", "active", "review")

REVIEW_HEADING_RE = re.compile(r"^## (?:(?P<start>\d+)(?:-(?P<end>\d+))?|(?P<file>file))$")
ReviewNote = namedtuple("ReviewNote", "file start end text")
Approval = namedtuple("Approval", "state approver")

_CONTROL = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]"
)


class CliError(Exception):
    pass


def clean(value):
    return _CONTROL.sub("", value) if isinstance(value, str) else value


def one_line(value):
    return clean(value).replace("\t", " ").replace("\r", " ").replace("\n", " ")


# --- the tree ----------------------------------------------------------------


def state_root(value=None):
    """`--root` when given, else $AI_SDLC_STATE, else the cwd's tree."""
    if value:
        root = sdlc_check.state_root(os.path.abspath(value))[0]
        if root is None:
            raise CliError(f"no state tree at {value}")
        return root
    named = os.environ.get("AI_SDLC_STATE")
    if named and sdlc_check.is_state_tree(named):
        return os.path.abspath(named)
    root = sdlc_check.state_root(os.getcwd())[0]
    if root is None:
        raise CliError("no state tree found; pass --root or set AI_SDLC_STATE")
    return root


def find_feature(root, key):
    nodes, _ = sdlc_check.load(root)
    matches = [
        node
        for node in nodes.values()
        if node.kind == "feature" and (node.id == key or node.id == "feature:" + key)
    ]
    if len(matches) > 1:
        raise CliError(
            "feature {!r} is ambiguous in {}: {}".format(
                key, root, ", ".join(sorted(node.id for node in matches))
            )
        )
    return matches[0] if matches else None


def resolve_feature(key, root):
    feature = find_feature(root, key)
    if feature is None:
        raise CliError(f"no feature {key!r} in the state tree at {root}")
    return feature


def approver(path):
    if not path:
        return None
    output = sdlc_check.git(
        os.path.dirname(path), "log", "-1", "--format=%an %cs", "--", os.path.basename(path)
    )
    return output.strip() if output else None


def approval_state(feature):
    ok = sdlc_check.valid_approval(feature.data.get("approval"))
    return Approval("approved" if ok else "missing", approver(feature.path))


def approval_at(feature):
    record = feature.data.get("approval")
    return record["at"] if sdlc_check.valid_approval(record) else None


def approval_mismatch(feature):
    record = feature.data.get("approval")
    if not sdlc_check.valid_approval(record):
        return None
    try:
        current = sdlc_check.approval_sha(feature.path)
    except OSError as exc:
        raise CliError(f"cannot hash {feature.path}: {exc}") from exc
    return (record["sha"], current) if current != record["sha"] else None


def targets(feature):
    return [ref for ref in (feature.data.get("targets") or []) if isinstance(ref, str)]


def task_record(task):
    return {
        "id": task.id,
        "title": task.data.get("title") or "",
        "status": task.data.get("status") or "",
        "blocked_by": [ref for ref in (task.data.get("blocked_by") or []) if isinstance(ref, str)],
    }


def task_index(nodes):
    return {node.id: task_record(node) for node in nodes.values() if node.kind == "task"}


def feature_tasks(feature, nodes):
    return sorted(
        (
            node
            for node in nodes.values()
            if node.kind == "task" and sdlc_check.task_feature_id(node.path) == feature.id
        ),
        key=lambda node: node.path,
    )


def task_status(task, tasks_by_id):
    status = task.get("status") or "proposed"
    if status not in TERMINAL_TASK_STATUSES:
        for ref in task.get("blocked_by") or []:
            if (tasks_by_id.get(ref) or {}).get("status") not in TERMINAL_TASK_STATUSES:
                return "blocked"
    return status


def write_state(path, values):
    try:
        sdlc_check.write_state(path, values)
    except (sdlc_check.FrontmatterError, OSError) as exc:
        raise CliError(f"cannot write {path}: {exc}") from exc


# --- reviews -----------------------------------------------------------------


def feature_reviews(feature):
    directory = os.path.join(os.path.dirname(feature.path), "reviews")
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return []
    return [
        os.path.join(directory, name)
        for name in names
        if name.endswith(".md") and not name.startswith(".")
    ]


def review_summary(path):
    timestamp = os.path.splitext(os.path.basename(path))[0]
    first = ""
    with open(path, encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.strip():
                first = line.strip()
                break
    return timestamp, first


def print_reviews(feature, full=False):
    reviews = feature_reviews(feature)
    print("\n--- reviews ---")
    if not reviews:
        print("(no reviews)")
        return
    for path in reviews:
        timestamp, first = review_summary(path)
        print(f"{path}  [{timestamp}] {first}")
    if full:
        for path in reviews:
            with open(path, encoding="utf-8", errors="ignore") as handle:
                print(f"\n[{path}]\n{handle.read().rstrip()}")


def review_template(name, title, body):
    header = [
        f"# Review notes for {name} — {title}",
        "#",
        "# Write each note under its own heading, then save and quit:",
        "#   ## 3      one body line",
        "#   ## 10-12  a line range",
        "#   ## file   the whole feature",
        "# Leave the file with no headings to cancel.",
        "#",
        "# --- feature body ---",
    ]
    numbered = [f"# {number:4d}| {clean(line)}" for number, line in enumerate(body.split("\n"), 1)]
    return "\n".join(header + numbered) + "\n"


def parse_review_notes(text, body, name):
    """Parse `## <line>`, `## <start>-<end>` and `## file` note headings."""
    notes: list[ReviewNote] = []
    body_lines = body.split("\n")
    current_start: int | None = None
    current_end: int | None = None
    current_lines: list[str] | None = None

    def finish() -> None:
        nonlocal current_start, current_end, current_lines
        if current_lines is None:
            return
        lines = current_lines
        while lines and not lines[-1].strip():
            lines.pop()
        while lines and not lines[0].strip():
            lines.pop(0)
        text_value = "\n".join(line.rstrip() for line in lines).strip()
        if text_value:
            notes.append(ReviewNote(name, current_start, current_end, text_value))
        current_start = None
        current_end = None
        current_lines = None

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("## "):
            finish()
            match = REVIEW_HEADING_RE.match(line)
            if match is None:
                raise CliError(f"notes line {number}: bad heading {line!r}")
            if match.group("file"):
                current_start = None
                current_end = None
                current_lines = []
            else:
                start = int(match.group("start"))
                end = int(match.group("end")) if match.group("end") else None
                if start < 1 or start > len(body_lines):
                    raise CliError(f"notes line {number}: line {start} is outside the feature body")
                if end is not None and (end < start or end > len(body_lines)):
                    raise CliError(f"notes line {number}: line range {start}-{end} is invalid")
                current_start = start
                current_end = end
                current_lines = []
        elif current_lines is None:
            if line.strip() and not line.startswith("#"):
                raise CliError(f"notes line {number}: text before the first heading")
        else:
            current_lines.append(line)
    finish()
    return notes


def edit_review_notes(template):
    editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
    command = shlex.split(editor)
    if not command:
        raise CliError("editor is empty")
    handle, path = tempfile.mkstemp(prefix="sdlc-review-", suffix=".md")
    os.close(handle)
    try:
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(template)
        try:
            proc = subprocess.run([*command, path])
        except FileNotFoundError:
            raise CliError(f"editor not found: {command[0]}") from None
        if proc.returncode != 0:
            raise CliError(f"editor exited {proc.returncode}")
        with open(path, encoding="utf-8") as stream:
            return stream.read()
    finally:
        os.unlink(path)


def review_quote(note, body_lines, limit=20):
    """Quote the reviewed body lines; anchors are advisory, the quote is exact."""
    if not note.start:
        return None
    start = max(note.start, 1)
    end = min(note.end or start, len(body_lines))
    if start > end:
        return None
    picked = body_lines[start - 1 : end][:limit]
    quoted = "\n".join("> " + clean(line) for line in picked)
    if end - start + 1 > limit:
        quoted += "\n> …"
    return quoted


def render_review(title, body, notes, label):
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
    body_lines = body.split("\n")
    blocks = []
    for note in notes:
        if note.start and note.end and note.end != note.start:
            location = f"lines {note.start}–{note.end}"
        elif note.start:
            location = f"line {note.start}"
        else:
            location = "file"
        block = [f"### {location}"]
        quote = review_quote(note, body_lines)
        if quote:
            block += ["", quote]
        block += ["", clean(note.text)]
        blocks.append("\n".join(block))
    subject = f"## Review — {label} {one_line(title)} (design sha256:{digest[:12]})"
    return "\n\n".join([subject] + blocks) + "\n"


def git_commit(root, *args):
    proc = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise CliError(proc.stderr.strip() or f"git {args[0]} failed")
    return proc.stdout.strip()


# --- commands ----------------------------------------------------------------


def cmd_check(args):
    argv = ["--root", state_root(args.root), "check"]
    return sdlc_check.main(argv)


def cmd_verify(args):
    argv = ["--root", state_root(args.root), "verify"]
    if args.stamp:
        argv.append("--stamp")
    return sdlc_check.main(argv)


def cmd_dream(args):
    argv = ["--root", state_root(args.root), "dream"]
    if args.message:
        argv.append("--message")
    return sdlc_check.main(argv)


def cmd_prune(args):
    argv = ["--root", state_root(args.root), "prune", args.feature]
    return sdlc_check.main(argv)


def cmd_list(args):
    root = state_root(getattr(args, "root", None))
    nodes, _ = sdlc_check.load(root)
    features = sorted((n for n in nodes.values() if n.kind == "feature"), key=lambda n: n.id)
    if not args.all:
        features = [n for n in features if n.data.get("status") != "abandoned"]
    if args.format == "path":
        for feature in features:
            print(
                "\t".join(
                    [
                        feature.id,
                        one_line(feature.data.get("title") or ""),
                        feature.data.get("status") or "?",
                        clean(feature.path),
                    ]
                )
            )
        return
    if args.format == "json":
        print(
            json.dumps(
                [
                    {
                        "id": feature.id,
                        "title": feature.data.get("title") or "",
                        "status": feature.data.get("status") or "?",
                        "approval": approval_state(feature).state,
                        "path": feature.path,
                    }
                    for feature in features
                ],
                indent=2,
            )
        )
        return
    for feature in features:
        suffix = "+approved" if approval_state(feature).state == "approved" else "+unapproved"
        print(
            "{} [{}] {}".format(
                feature.id,
                (feature.data.get("status") or "?") + suffix,
                one_line(feature.data.get("title") or ""),
            )
        )


def cmd_show(args):
    root = state_root(getattr(args, "root", None))
    feature = resolve_feature(args.feature, root)
    nodes, _ = sdlc_check.load(root)
    approval = approval_state(feature)
    print(f"path: {feature.path}")
    print(
        "status={} targets={} approval={} approved_at={} approved_by={}".format(
            feature.data.get("status") or "?",
            ", ".join(targets(feature)) or "-",
            approval.state,
            approval_at(feature) or "-",
            approval.approver or "-",
        )
    )
    print(clean(feature.body))
    print_reviews(feature, full=getattr(args, "reviews", False))
    print("\n--- tasks ---")
    tasks_by_id = task_index(nodes)
    tasks = feature_tasks(feature, nodes)
    if not tasks:
        print("(no tasks)")
    for task in tasks:
        record = task_record(task)
        print(
            "{} [{}] {}  <- {}".format(
                task.id,
                task_status(record, tasks_by_id),
                one_line(record["title"]),
                ", ".join(record["blocked_by"]) or "-",
            )
        )
        print(f"  path: {task.path}")


def cmd_status(args):
    root = state_root(getattr(args, "root", None))
    feature = resolve_feature(args.feature, root)
    nodes, _ = sdlc_check.load(root)
    tasks_by_id = task_index(nodes)
    tasks = feature_tasks(feature, nodes)
    approval = approval_state(feature)
    statuses = [(task, task_status(task_record(task), tasks_by_id)) for task in tasks]
    open_count = sum(1 for _, status in statuses if status not in TERMINAL_TASK_STATUSES)
    ready = sum(1 for _, status in statuses if status == "todo")
    blocked = sum(1 for _, status in statuses if status == "blocked")
    print("{} {}".format(feature.id, one_line(feature.data.get("title") or "")))
    print("status=%s" % (feature.data.get("status") or "?"))
    print("targets=%s" % (", ".join(targets(feature)) or "-"))
    print(f"approval={approval.state}")
    print("approved_at=%s" % (approval_at(feature) or "-"))
    print("approved_by=%s" % (approval.approver or "-"))
    print(f"tasks: open={open_count} ready={ready} blocked={blocked}")
    for task, status in statuses:
        record = task_record(task)
        print(
            "  {} [{}] {} blocked_by={}".format(
                task.id, status, one_line(record["title"]), ", ".join(record["blocked_by"]) or "-"
            )
        )


def _approval_time(record):
    try:
        return datetime.datetime.fromisoformat(record).timestamp()
    except (TypeError, ValueError):
        return 0.0


def pick_next(nodes):
    """The approved, unfinished feature: priority desc, then approval.at asc."""
    chosen = []
    for node in nodes.values():
        if node.kind != "feature":
            continue
        if node.data.get("status") not in UNFINISHED_FEATURE_STATUSES:
            continue
        if approval_state(node).state != "approved":
            continue
        priority = node.data.get("priority", 0)
        if isinstance(priority, bool) or not isinstance(priority, int):
            priority = 0
        chosen.append((-priority, _approval_time(approval_at(node)), node.id, node))
    if not chosen:
        return None
    chosen.sort(key=lambda item: item[:3])
    return chosen[0][3]


def cmd_next(args):
    root = state_root(getattr(args, "root", None))
    nodes, _ = sdlc_check.load(root)
    if args.feature is not None:
        feature = resolve_feature(args.feature, root)
    else:
        feature = pick_next(nodes)
        if feature is None:
            raise CliError(f"no approved, unfinished feature in the state tree at {root}")

    if approval_state(feature).state != "approved":
        raise CliError(
            "{} is not approved; ask the human, then run 'sdlc approve {}'".format(
                feature.id, feature.id.split(":", 1)[1]
            )
        )
    mismatch = approval_mismatch(feature)
    if mismatch is not None:
        raise CliError(
            "{} approval sha mismatch: approved {}, now {}; the prose moved after "
            "approval: re-approve with 'sdlc approve {}'".format(
                feature.id, mismatch[0], mismatch[1], feature.id.split(":", 1)[1]
            )
        )
    tasks_by_id = task_index(nodes)
    tasks = feature_tasks(feature, nodes)
    open_tasks = []
    for task in tasks:
        record = task_record(task)
        status = task_status(record, tasks_by_id)
        if status == "todo":
            print(
                "{} [todo] {}  (feature {})".format(task.id, one_line(record["title"]), feature.id)
            )
            return
        if status not in TERMINAL_TASK_STATUSES:
            open_tasks.append((task, record, status))
    blocked = [
        "  {} is blocked by {}".format(task.id, ", ".join(record["blocked_by"]))
        for task, record, status in open_tasks
        if status == "blocked"
    ]
    if blocked:
        raise CliError("no ready tasks for {}\n{}".format(feature.id, "\n".join(blocked)))
    if not open_tasks:
        raise CliError(f"no ready tasks for {feature.id}: no open tasks")
    raise CliError(f"no ready tasks for {feature.id}: no task is status:todo")


def cmd_approve(args):
    root = state_root(getattr(args, "root", None))
    feature = resolve_feature(args.feature, root)
    at = datetime.datetime.now(datetime.UTC).replace(microsecond=0).isoformat()
    try:
        sha = sdlc_check.approval_sha(feature.path)
    except OSError as exc:
        raise CliError(f"cannot hash {feature.path}: {exc}") from exc
    write_state(feature.path, {"approval": {"at": at, "sha": sha}})
    nodes, _ = sdlc_check.load(root)
    released = 0
    for task in feature_tasks(feature, nodes):
        if task.data.get("status") != "proposed":
            continue
        write_state(task.path, {"status": "todo"})
        released += 1
    print(f"approved {feature.id} at {at} sha256:{sha}")
    print(f"released {released} task(s)")


def _feature_transition(args, status):
    root = state_root(getattr(args, "root", None))
    feature = resolve_feature(args.feature, root)
    if status == "done":
        nodes, _ = sdlc_check.load(root)
        tasks_by_id = task_index(nodes)
        open_tasks = [
            task.id
            for task in feature_tasks(feature, nodes)
            if task_status(task_record(task), tasks_by_id) not in TERMINAL_TASK_STATUSES
        ]
        if open_tasks:
            raise CliError("{} has open tasks: {}".format(feature.id, ", ".join(open_tasks)))
    write_state(feature.path, {"status": status})
    print(f"{feature.id} is {status}")


def cmd_complete(args):
    _feature_transition(args, "done")


def cmd_cancel(args):
    _feature_transition(args, "abandoned")


def cmd_review(args):
    root = state_root(getattr(args, "root", None))
    feature = resolve_feature(args.feature, root)
    slug = feature.id.split(":", 1)[1]
    name = f"{slug}.md"
    title = feature.data.get("title") or ""
    text = edit_review_notes(review_template(name, title, feature.body))
    notes = parse_review_notes(text, feature.body, name)
    if not notes:
        print("no review notes")
        return

    rendered = render_review(title, feature.body, notes, feature.id)
    if args.dry_run:
        print(rendered, end="")
        return

    timestamp = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    git_commit(root, "rev-parse", "--git-dir")
    directory = os.path.join(os.path.dirname(feature.path), "reviews")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, f"{timestamp}.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(rendered)
    git_commit(root, "add", path)
    git_commit(root, "commit", "-m", f"docs(reviews): {slug} {timestamp}")
    print(f"wrote {path}")
    print("committed {}".format(git_commit(root, "rev-parse", "HEAD")))


def _principle_slug(path):
    return os.path.basename(os.path.dirname(os.path.abspath(path)))


def cmd_promote(args):
    root = state_root(getattr(args, "root", None))
    proposed = os.path.join(root, "principles", "proposed")
    key = args.principle.split(":", 1)[-1]
    source = next(
        (
            path
            for path in (
                os.path.join(proposed, key + ".md"),
                os.path.join(proposed, key, "principle.md"),
            )
            if os.path.isfile(path)
        ),
        None,
    )
    if source is None:
        raise CliError(f"no proposal {key!r} under {proposed}")

    data, body = sdlc_check.parse(source)
    replaces = data.get("replaces")
    target = os.path.join(root, "principles", key, "principle.md")
    if isinstance(replaces, str) and replaces:
        target = os.path.join(root, replaces)
        if not os.path.isfile(target):
            raise CliError(f"{source} replaces {replaces}, which does not exist")
    data.pop("id", None)
    data.pop("replaces", None)

    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(sdlc_check.frontmatter_text(data, body))
    if os.path.abspath(source) != os.path.abspath(target):
        os.remove(source)
    return _repin(root, target, replaces)


def _repin(root, target, replaced):
    """Point every pin at the promoted bytes; keep the prose as it stands."""
    new_id = "principle:" + _principle_slug(target)
    old_id = None
    if isinstance(replaced, str) and replaced:
        old_id = "principle:" + os.path.basename(os.path.dirname(replaced))
    moved = sdlc_check.blob(target)
    nodes, _ = sdlc_check.load(root)
    repinned = 0
    for node in nodes.values():
        data, body = sdlc_check.parse(node.path)
        pins = data.get("principles")
        if not isinstance(pins, dict):
            continue
        changed = False
        if old_id and old_id != new_id and old_id in pins:
            pins[new_id] = moved
            del pins[old_id]
            changed = True
        elif new_id in pins and pins[new_id] != moved:
            pins[new_id] = moved
            changed = True
        if changed:
            with open(node.path, "w", encoding="utf-8") as handle:
                handle.write(sdlc_check.frontmatter_text(data, body))
            repinned += 1
    sdlc_check.git(root, "add", "-A")
    print(f"promoted {new_id} to {os.path.relpath(target, root)}; repinned {repinned} node(s)")
    return 0


# --- parser ------------------------------------------------------------------


def feature_arg(parser, required=True):
    parser.add_argument(
        "feature", nargs=None if required else "?", help="feature:<slug> or a bare slug"
    )


def build_parser():
    parser = argparse.ArgumentParser(
        prog="sdlc", description="SDLC control plane over the state tree."
    )
    parser.add_argument(
        "--root", default=None, help="state tree (default: $AI_SDLC_STATE, else the cwd)"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        sub_parser = sub.add_parser(name, help=help_text)
        sub_parser.add_argument("--root", default=argparse.SUPPRESS)
        return sub_parser

    p = command("check", "report findings in the state tree")
    p.set_defaults(fn=cmd_check)
    p = command("verify", "run claims against the world")
    p.add_argument("--stamp", action="store_true")
    p.set_defaults(fn=cmd_verify)
    p = command("dream", "reconcile the projection with the world")
    p.add_argument(
        "--message",
        action="store_true",
        help="print the one-line commit subject that records this pass",
    )
    p.set_defaults(fn=cmd_dream)

    p = command("prune", "delete a committed done or abandoned feature")
    feature_arg(p)
    p.set_defaults(fn=cmd_prune)

    p = command("list", "list features")
    p.add_argument("--all", action="store_true", help="include abandoned features")
    p.add_argument("--format", choices=("human", "path", "json"), default="human")
    p.set_defaults(fn=cmd_list)

    p = command("show", "print a feature body, reviews, and tasks")
    feature_arg(p)
    p.add_argument(
        "--reviews", action="store_true", help="print the full review notes, not just their paths"
    )
    p.set_defaults(fn=cmd_show)

    p = command("status", "approval and task state of a feature")
    feature_arg(p)
    p.set_defaults(fn=cmd_status)

    p = command("next", "print the next ready task")
    feature_arg(p, required=False)
    p.set_defaults(fn=cmd_next)

    p = command("approve", "record human approval over the prose and tasks")
    feature_arg(p)
    p.set_defaults(fn=cmd_approve)

    p = command("complete", "mark a feature done when no task is open")
    feature_arg(p)
    p.set_defaults(fn=cmd_complete)

    p = command("cancel", "abandon a feature")
    feature_arg(p)
    p.set_defaults(fn=cmd_cancel)

    p = command(
        "review",
        "annotate a feature in your editor and commit the notes under features/<slug>/reviews/",
    )
    feature_arg(p)
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="print the notes file instead of writing and committing it",
    )
    p.set_defaults(fn=cmd_review)

    p = command("promote", "move a proposed principle into principles/")
    p.add_argument("principle", help="proposal slug or principle:<slug>")
    p.set_defaults(fn=cmd_promote)
    return parser


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = build_parser().parse_args(argv or ["--help"])
    try:
        return args.fn(args) or 0
    except Exception as exc:
        if isinstance(exc, (CliError, sdlc_check.CheckError)):
            sys.stderr.write(f"{exc}\n")
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
