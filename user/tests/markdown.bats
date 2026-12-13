#!/usr/bin/env bats
# Helix's markdown save path: the formatter reflows prose at 120, and the rumdl
# diagnostics read the same user config from any working directory.

load helpers

setup() {
    command -v rumdl >/dev/null 2>&1 || skip "rumdl not installed"
    python3 -c 'import tomllib' >/dev/null 2>&1 || skip "python3 tomllib missing"

    # rumdl has no project config here, so it falls back to the user-level file
    # at $XDG_CONFIG_HOME/rumdl/rumdl.toml. Point HOME at a fixture so the test
    # proves discovery instead of reading the machine's own config.
    fake_home=$BATS_TEST_TMPDIR/home
    mkdir -p "$fake_home/.config/rumdl"
    # rumdl prints the resolved path, and macOS has /var under /private.
    fake_home=$(cd "$fake_home" && pwd -P)
    cp "$dotfiles_root/common/.config/rumdl/rumdl.toml" "$fake_home/.config/rumdl/rumdl.toml"

    # 39 four-letter words: 39 * 4 + 38 spaces = 194 characters, with no
    # trailing space, so MD013 is the only rule that fires.
    paragraph=$(printf 'word %.0s' {1..38})word
    prose_dir=$BATS_TEST_TMPDIR/prose
    mkdir -p "$prose_dir"
    prose_file=$prose_dir/prose.md
    printf '# Title\n\n%s\n' "$paragraph" >"$prose_file"

    # A directory with no rumdl or markdown config above it.
    elsewhere=$BATS_TEST_TMPDIR/elsewhere
    mkdir -p "$elsewhere"
}

# The exact command Helix runs, read from the language definition so the test
# cannot drift from the config it guards.
formatter_argv() {
    python3 - "$dotfiles_root/common/.config/helix/languages.toml" <<'PY'
import sys, tomllib
with open(sys.argv[1], "rb") as handle:
    languages = tomllib.load(handle)["language"]
markdown = next(language for language in languages if language["name"] == "markdown")
formatter = markdown["formatter"]
print(formatter["command"])
for argument in formatter["args"]:
    print(argument)
PY
}

lsp_diagnostic() {  # lsp_diagnostic <home> <file>: print the MD013 message
    env HOME="$1" XDG_CONFIG_HOME="$1/.config" python3 - "$2" <<'PY'
import json, os, select, subprocess, sys, time

# One deadline for the whole exchange: a server that stays up but stops
# answering, or a pipe that reports readable forever, must fail the suite.
DEADLINE_SECONDS = 60
deadline = time.monotonic() + DEADLINE_SECONDS
path = sys.argv[1]
server = subprocess.Popen(
    ["rumdl", "server"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.DEVNULL,
)

def remaining():
    left = deadline - time.monotonic()
    if left <= 0:
        raise SystemExit(f"the LSP exchange exceeded its {DEADLINE_SECONDS}s deadline")
    return left

def send(message):
    body = json.dumps(message).encode()
    try:
        server.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        server.stdin.flush()
    except BrokenPipeError:
        raise SystemExit("the LSP server exited before its request was sent") from None

def read(size, part):
    descriptor = server.stdout.fileno()
    ready, _, _ = select.select([descriptor], [], [], remaining())
    if not ready:
        raise SystemExit("timed out waiting for the LSP")
    chunk = os.read(descriptor, size)
    if not chunk:
        raise SystemExit(f"the LSP server exited before its {part} was complete")
    return chunk

def receive():
    header = b""
    while b"\r\n\r\n" not in header:
        header += read(1, "header")
    length = int(next(
        line.split(b":", 1)[1]
        for line in header.split(b"\r\n")
        if line.lower().startswith(b"content-length")
    ))
    body = b""
    while len(body) < length:
        body += read(length - len(body), "body")
    return json.loads(body)

try:
    send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "processId": None,
        "rootUri": "file://" + os.path.dirname(path),
        "capabilities": {},
    }})
    while receive().get("id") != 1:
        pass
    send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
        "textDocument": {
            "uri": "file://" + path,
            "languageId": "markdown",
            "version": 1,
            "text": open(path).read(),
        },
    }})
    for _ in range(50):
        message = receive()
        if message.get("method") != "textDocument/publishDiagnostics":
            continue
        for diagnostic in message["params"]["diagnostics"]:
            if diagnostic.get("code") == "MD013":
                print(diagnostic["message"])
                raise SystemExit(0)
        raise SystemExit("MD013 was not in the published diagnostics")
    raise SystemExit("no diagnostics were published")
finally:
    if server.poll() is None:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
PY
}

@test "the Helix formatter reflows a 194-character paragraph to at most 120" {
    [ "$(awk 'NR == 3 { print length }' "$prose_file")" -eq 194 ]
    formatter=()  # no mapfile: macOS runs bats under bash 3.2
    while IFS= read -r arg; do formatter+=("$arg"); done < <(formatter_argv)
    [ "${#formatter[@]}" -ge 2 ]
    cd "$prose_dir" || return 1  # Helix runs the formatter in the buffer's dir.
    run --separate-stderr env HOME="$fake_home" XDG_CONFIG_HOME="$fake_home/.config" \
        "${formatter[@]}" <"$prose_file"
    assert_success
    longest=$(printf '%s\n' "$output" \
        | awk '{ if (length > longest) longest = length } END { print longest + 0 }')
    if [ "$longest" -eq 0 ] || [ "$longest" -gt 120 ]; then
        printf 'longest formatted line: %s\n%s\n' "$longest" "$output" >&2
        return 1
    fi
}

@test "rumdl diagnostics report MD013 at 120 from an arbitrary directory" {
    cd "$elsewhere" || return 1
    run env HOME="$fake_home" XDG_CONFIG_HOME="$fake_home/.config" rumdl config file
    assert_success
    assert_output "$fake_home/.config/rumdl/rumdl.toml"

    run env HOME="$fake_home" XDG_CONFIG_HOME="$fake_home/.config" rumdl check "$prose_file"
    assert_output --partial "[MD013]"
    # semantic-line-breaks reports the packing it would do, not the width.
    assert_output --partial "semantic line breaks"

    # 120 is the configured threshold, not a coincidence: the same paragraph
    # sits inside a 400-column limit without complaint.
    run env HOME="$fake_home" XDG_CONFIG_HOME="$fake_home/.config" \
        rumdl check --config 'MD013.line-length=400' "$prose_file"
    assert_success
}

@test "the rumdl LSP publishes MD013 at 120 from an arbitrary directory" {
    cd "$elsewhere" || return 1
    run lsp_diagnostic "$fake_home" "$prose_file"
    assert_success
    assert_output --partial "semantic line breaks"
}

@test "the LSP helper fails fast when the server exits before replying" {
    fake_bin=$BATS_TEST_TMPDIR/bin
    mkdir -p "$fake_bin"
    printf '#!/bin/sh\nexit 1\n' >"$fake_bin/rumdl"
    chmod +x "$fake_bin/rumdl"

    export PATH="$fake_bin:$PATH"
    SECONDS=0
    run lsp_diagnostic "$fake_home" "$prose_file"
    assert_failure
    assert_output --partial "the LSP server exited"
    [ "$SECONDS" -lt 10 ]
}
