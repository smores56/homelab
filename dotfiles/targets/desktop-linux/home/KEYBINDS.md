# Keybinds

One grammar for Umbriel + Noctalia on Linux and AeroSpace on macOS. The configs
are the source of truth; this page is the contract they must keep.

## Modifier grammar

| Symbol | Linux (Umbriel) | macOS (AeroSpace) |
| --- | --- | --- |
| **Nav** | `Mod` = Super | `Ctrl` |
| **Act** | `Mod` = Super | `Cmd+Ctrl` |
| **Shift** | movement or paired escalation | same |

- **Nav** is only for the movement keys: arrows, PageUp/PageDown, Home/End,
  and the switcher's Tab.
- **Act** is for anything printed: letters, punctuation, Space. On macOS it is
  `Cmd+Ctrl` because `Ctrl+letter` belongs to readline and the apps, `Ctrl+[`
  is Esc, and `Ctrl+Space` cycles input sources.
- **Shift** pairs movement with focus (focus → move) and turns width into
  height or maximize into native fullscreen. The logged exceptions below are
  the only ones, and it never hides a destructive action.
- Plain **Cmd** stays macOS's: `Cmd+Space` (Spotlight), `Cmd+Tab` (switcher),
  `Cmd+W` (close window).
- Linux-only **Mod+Alt** is the utility layer; Linux-only **Mod+Ctrl** adds the
  scrolling-layout extras and the row-focus fallback under tab navigation.
  Neither is part of the shared core.

## Workspaces

`primary` and `secondary` are the only workspaces, one per monitor: primary
prefers the external display, secondary the built-in panel. On a single monitor
both live there and the chords still work.

`PageUp` focuses `primary`, `PageDown` focuses `secondary`; the chord for the
already-focused workspace is a no-op. `Shift+Page` sends the focused
window/column to that workspace and follows it. Each output carries a static
one-workspace inventory, so there is no spare dynamic workspace: the stock
numeric chords clamp to the sole workspace instead of creating one.

## Movement

| Action | Linux | macOS |
| --- | --- | --- |
| focus ←/→ (tabs first) | `Mod+Left/Right` | `ctrl-left/right` |
| focus ↑/↓ | `Mod+Up/Down` | `ctrl-up/down` |
| previous/next tab | `Mod+Left/Right` | `ctrl-up/down` |
| move window/column ←/→ | `Mod+Shift+Left/Right` | `ctrl-shift-left/right` |
| move row / reorder tab ↑/↓ | `Mod+Shift+Up/Down` | `ctrl-shift-up/down` |
| direct row move ↑/↓ | `Mod+Shift+J/K` | — |
| focus `primary` / `secondary` | `Mod+Page_Up` / `Mod+Page_Down` | `ctrl-pageUp` / `ctrl-pageDown` |
| send + follow | `Mod+Shift+Page_Up` / `Mod+Shift+Page_Down` | `ctrl-shift-pageUp` / `ctrl-shift-pageDown` |
| first/last column | `Mod+Home` / `Mod+End` | — |
| move first/last | `Mod+Shift+Home` / `Mod+Shift+End` | — |
| width −/+ | `Mod+Minus` / `Mod+Equal` | `cmd-ctrl-minus` / `cmd-ctrl-equal` |
| height −/+ | `Mod+Shift+Minus` / `Mod+Shift+Equal` | `cmd-ctrl-shift-minus` / `cmd-ctrl-shift-equal` |

`Mod+Left/Right` walk the focused tab group before the column edge, then fall
through to the neighbouring column or output. `umbriel-focus-or-tab` reads one
window listing and runs the native tab or focus action. On Umbriel those arrows
are the only tab step; there is no separate tabs-only chord.

On Umbriel the wheel follows the same grammar: `Mod+WheelUp/Down` focuses
`primary`/`secondary`, `Mod+Shift+WheelUp/Down` sends and follows,
`Mod+WheelLeft/Right` focuses a window, and `Mod+Shift+WheelLeft/Right` moves
one.

## Windows, apps, shell

| Action | Linux | macOS |
| --- | --- | --- |
| tiles / flat | `Mod+D` | `cmd-ctrl-d` |
| toggle tabs / stacked | `Mod+G` | `cmd-ctrl-g` |
| toggle floating | `Mod+Alt+V` | `cmd-ctrl-v` |
| maximize | `Mod+F` | `cmd-ctrl-f` |
| native fullscreen | `Mod+Shift+F` | `cmd-ctrl-shift-f` |
| close | `Mod+Q` | `cmd-q` |
| switcher | `Mod+Tab` | `Cmd+Tab` (native) |
| terminal | `Mod+T` | `cmd-ctrl-t` |
| opencode / Claude | `Mod+A` | `cmd-ctrl-a` |
| browser | `Mod+B` | `cmd-ctrl-b` |
| restore layout | `Mod+Alt+L` | `cmd-alt-l` |
| caffeine | `Mod+Alt+C` | `cmd-alt-c` |
| calendar | `Mod+C` | `cmd-ctrl-c` |
| files | `Mod+O` | `cmd-ctrl-o` |
| email | `Mod+E` | `cmd-ctrl-e` |
| launcher | `Mod+Space` | `Cmd+Space` (native) |
| settings | `Mod+Comma` | `cmd-ctrl-comma` |
| clipboard history | `Mod+V` | — |
| lock | `Mod+L` | `Cmd+Ctrl+Q` (native) |
| screenshot region / monitor / window | `Print` / `Ctrl+Print` / `Alt+Print` | `f13` / `ctrl-f13` / `alt-f13` |
| session menu | `Mod+Escape` | — |

`Mod+B` opens the current https handler, the native Zen the runtime
extension ships by default; when a browser window is already open it focuses
that window instead of opening another. Zen uses its `~/.zen` profile.
On macOS `cmd-ctrl-b`, `cmd-ctrl-e` and `cmd-ctrl-c` open
the default https, mailto and webcal handlers through `default-app`.
`Mod+A`, `Mod+B` and `Mod+O` go through `umbriel-run-or-raise`: focus the
app's first window through Umbriel, or launch its XDG handler when none is
open. A follows `x-scheme-handler/opencode`, B the current https handler, and
O `inode/directory`. `Mod+E` and `Mod+C` raise or launch Fastmail through
`umbriel-run-or-raise`; the Flatpak is the default mailto, calendar-file and
webcal handler, and its desktop app has no calendar-only switch so both chords
open the one Fastmail window. `cmd-ctrl-c` opens Calendar.app.
`Mod+A` opens OpenCode desktop, the official self-updating Linux install under
`~/.local/opt/opencode-desktop`; the OpenCode CLI on the host is the mise
`github:sst/opencode` shim.
`cmd-ctrl-a` opens the Claude desktop app.
`Mod+O` opens Luciole, the extension's file manager and the `inode/directory`
handler; Luciole is also the FileChooser portal backend, so portal Open and
Save dialogs use it with GTK as the fallback. `Mod+Alt+C` toggles the built-in
Noctalia caffeine idle inhibitor, and `cmd-alt-c` toggles macOS's built-in
`caffeinate -di` assertion through the `caffeine-toggle` helper; either one
keeps the machine awake until toggled off. The Zellij zjstatus bar shows a
filled gold coffee cup while the machine is kept awake and an outline cup
otherwise; both toggles ask zjstatus to rerun the indicator command immediately,
while the 5s poll catches changes made elsewhere. `Mod+T` keeps the named Zellij
session; the XDG terminal handler is the Ghostty fallback, not the primary
session.
`Mod+Left/Right` walk tabs and then columns; `Mod+Up/Down` stays stack
movement.

## Tab groups

`Mod+G` toggles the focused column between stacked rows and tabs.
`Mod+Up/Down` stays native stack movement. `Mod+Left/Right` step through the
focused group's tabs and leave the group at its edge for the next
column/output.
`Mod+Shift+Up/Down` reorders the focused tab inside its group; at the group
edge it falls through to the normal move, taking the tab out, and a lone window
meeting a group joins it as a tab. `Mod+Shift+J/K` keep the direct row move.
`Mod+Ctrl+Comma/Period` pulls the neighbouring column's window in as a tab,
while `Mod+Alt+Comma/Period` expels the focused window or tab into its own
column.

## Terminal window

`Mod+T` and the app-menu Zellij entry run `zellij-terminal main`: it attaches
the machine's one session, whose window the desktop app reuses, or creates it
when it is absent. Ghostty is the fallback: its desktop entry is the
`x-terminal-emulator` and `x-scheme-handler/terminal` handler, so a program
that asks for a terminal gets a standalone Ghostty window with Zellij's
palette, font and opacity. Zellij remains the `Mod+T` session. The terminal runs
at 0.8 opacity with a compositor blur behind it, so the desktop shows through
while the Rose Pine text stays readable.

Closing a window keeps the session running; the tray or `zellij terminal
--sessions` reopens it. A separately opened terminal window is another session
and is left alone. The app-menu entry keeps the `-e` command contract, and
`terminal_requests "existing_session"` lands such a command as a tab in the
focused session.

## macOS-only

`cmd-ctrl-s` opens or focuses Slack and its quick switcher, left open if it
already is. `cmd-ctrl-j` opens a default-browser tab in its `@jira` search
engine, ready for an issue key. Both run `app-action`.

`cmd-alt-l` runs `aerospace-layout`, which launches whichever of those apps has
no window, then rebuilds the standing layout from each app's first window:
Zellij left of the default browser on `primary`, and the default mail app over
the default calendar left of Slack on `secondary`. The three handlers come from
the same `default-app` lookup as their chords. Other windows stay, to the right.

## Linux-only

`Mod+Alt`: `L` restores the laptop's coding layout, `V` toggle floating,
`A` control center, `C` caffeine, `S` Orca, `O` overview, `P` power off
monitors, `Slash` hotkey cheatsheet, `Escape` keyboard inhibit,
`Comma`/`Period` expel/consume with the neighbour.

`Mod+Alt+L` runs `umbriel-layout`: it follows the machine's https handler to the
current browser, launches the browser, Zellij and OpenCode if needed, puts
the browser on the left half, and tabs Zellij in front of OpenCode on the right
half of the workspace it was invoked from.

`Mod+Shift+Space` opens the native 1Password app's Quick Access with
`/usr/bin/1password --quick-access`. It deliberately overrides Umbriel's
packaged `window-move-to-scratchpad` default on this chord.

`Mod+Ctrl`: `R` previous width preset, `F` expand column, `V` floating/tiling
focus, `C` center column, `Up`/`Down` row-only focus. Bare `Mod+R` is the next
width preset, `Mod+M` maximize-to-edges, `Mod+G` toggles tabs. `Ctrl+Alt+Delete` quits
the session.

## Screenshots

`Print` opens Noctalia's region screenshot, `Ctrl+Print` captures the focused
monitor, and `Alt+Print` the focused window. Captures save to
`~/Pictures/Screenshots` as `Screenshot from <date> <time>-<mode>.png` (mode
`region`, `desktop` or `window`) and copy to the clipboard. Neither platform
defaults to that folder (Noctalia's is `~/Pictures`, macOS's `~/Desktop`), so
both set it. Umbriel exposes no screenshot action, so these spawn Noctalia's
IPC instead of a compositor one.

On macOS a PC keyboard's `Print` key arrives as F13, and AeroSpace binds the
same three chords to `screenshot region|monitor|window`, which wraps
`screencapture` with the same folder, name and clipboard copy. The built-in
keyboard has no F13, so there `Shift+Cmd+3/4/5` stay macOS's own; they save
to the same folder under macOS's own name, without the clipboard copy.

## Deliberate exceptions

- `Cmd+Q` is AeroSpace's `close --quit-if-last-window`, not app Quit; `Cmd+W`
  keeps the app's own close. Quit is the app menu or Dock.
- `Cmd+Ctrl+V` (floating) shadows paste-and-match-style in apps that use it.
- `Mod+V` is Noctalia clipboard history on Linux, so floating moves to
  `Mod+Alt+V`; macOS keeps `Cmd+Ctrl+V` for floating.
- `Cmd+Ctrl+F` (maximize) shadows Enter Full Screen; both mean fullscreen.
- `Cmd+Ctrl+D` is free again: files is `Cmd+Ctrl+O`, so Dictionary lookup works.
- `Cmd+Alt+L` restores the standing layout; `Cmd+Ctrl+L` stays free.
- `Cmd+Alt+C` toggles the built-in `caffeinate` assertion instead of using the
  `Cmd+Ctrl` Act layer, mirroring Linux's `Mod+Alt+C` utility chord; it shadows
  Finder's Option-Command-C Copy as Pathname.
- `Mod+G` / `Cmd+Ctrl+G` toggles tabs instead of `Mod+W`, because `Cmd+W` is
  the close chord on macOS.
- On Umbriel `Mod+Up/Down` stays stack movement; `Mod+Left/Right` walk tabs
  and then columns. `Mod+Shift+Up/Down` reorders tabs inside a group and falls
  through to the normal move at the edge; `Mod+Shift+J/K` keep the direct row
  move.
- `Ctrl+arrows` and `Ctrl+Shift+arrows` displace terminal word-jump and
  word-wise text selection; `Ctrl+PageUp/PageDown` displace browser tab
  cycling. Mission Control's chords are disabled in `mise.desktop-macos.toml`, so this
  is the deliberate cost of a Super-like primary modifier on macOS.
- Media, brightness and the app switcher are native on macOS.
- `ctrl-f13` is the one Ctrl chord off the movement keys: it mirrors
  `Ctrl+Print`, and F13 has no readline or app meaning to displace.
- Umbriel 1.0 replaced the built-in keybind set with the `[keybinds]` table
  instead of merging over it, so the extras this grammar keeps are explicit:
  `Mod+h/j/k` focus and `Mod+Shift+h/j/k/L` move (the vim `Mod+L` is lock
  here), `Mod+F1` next window, `Mod+Period` consume right,
  `Mod+Ctrl+Comma/Period` consume from the neighbour, `Mod+P` pin, and the
  stock `Mod+1..9` / `Mod+Shift+1..9` workspace positions. Width-back moved
  from `Mod+Shift+R` to `Mod+Ctrl+R` so the Shift layer stays movement-only.
  The output inventories hold one workspace each, so positions past the first
  clamp to it and do nothing. They are extras, not part of the shared
  contract.

## Implementation notes

- Umbriel's `column-move-to-workspace` already follows the moved window, so a
  send-and-follow is one action; AeroSpace uses
  `move-node-to-workspace --focus-follows-window …`.
- The workspace names are pinned with a static inventory per connector
  (`[output.DP-1] workspaces = ["primary"]`, `[output.eDP-1] workspaces =
  ["secondary"]`) plus the matching `[[workspace]] name = …` rules. Names
  resolve globally, so `Mod+Page_*` reaches the other monitor; numeric
  positions past the sole workspace clamp to it. Update the connectors if the
  monitor moves to a different port.
- The invariants are named workspaces, no old `Mod+Ctrl` move layer, Shift only
  on movement/escalation keys, no bare `ctrl+letter` on macOS, the shared action
  letters, the `Cmd+Q` exception, the Noctalia-backed screenshot chords and save
  policy, and the absence of the two niri-only chords (layout presets,
  centre-visible-columns).
