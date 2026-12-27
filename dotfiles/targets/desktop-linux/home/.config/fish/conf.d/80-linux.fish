# Linux desktops: abbreviations for tools only they have.
status is-interactive; or return

command -q gtrash; and abbr -a ct gtrash find --rm --force

# The todo list is one file on the Syncthing file plane; tuxedo takes the path.
abbr -a td tuxedo ~/Sync/todos/todo.txt
