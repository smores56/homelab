function sv --description 'print a cbonsai tree sized to the pane'
    if not command -q cbonsai
        printf 'sv: cbonsai is missing; run mise bootstrap\n' >&2
        return 127
    end
    set -l rows (tput lines 2>/dev/null)
    set -l cols (tput cols 2>/dev/null)
    test -n "$rows"; or set rows 24
    test -n "$cols"; or set cols 80
    # Height grows about 0.75 lives, width about 2; both factors leave a margin.
    set -l life (math "min(($cols - 6) / 2, ($rows - 4) * 6 / 5)")
    test $life -lt 10; and set life 10
    test $life -gt 200; and set life 200
    command cbonsai -p -L $life -s (date +%s)
end
