#!/bin/sh
# Run x11_input_verify.py once per keymap and per shallow visual, each against
# an X server of its own. Separate servers keep one keymap out of another
# pass's key table, and let the passes run at the same time. `-noreset` is what
# keeps the keymap: without it the server starts over, US layout and all, when
# its last client leaves -- which setxkbmap itself may be.
#
# Exits with the number of failed checks over every pass.
set -eu

LOGS="$(mktemp -d /tmp/autocontrol-x11-input-XXXXXX)"

# server_pass LABEL DISPLAY DEPTH KEYMAP ARGS...: one server, one pass; the exit status goes to LABEL.rc.
server_pass() {
    label="$1"; display="$2"; depth="$3"; keymap="$4"; shift 4
    rc=0
    (
        export DISPLAY="$display"
        Xvfb "$display" -screen 0 "1024x768x${depth}" -nolisten tcp -noreset >"$LOGS/$label.xvfb" 2>&1 &
        server=$!
        trap 'kill "$server" 2>/dev/null || true' EXIT
        ready=0
        for _ in $(seq 1 100); do
            if xdpyinfo >/dev/null 2>&1; then ready=1; break; fi
            sleep 0.1
        done
        if [ "$ready" -ne 1 ]; then
            echo "Xvfb never accepted a connection on $display"; cat "$LOGS/$label.xvfb"; exit 1
        fi
        # xev asks for focus through _NET_ACTIVE_WINDOW, which needs a window manager.
        openbox >"$LOGS/$label.openbox" 2>&1 &
        manager=$!
        trap 'kill "$manager" "$server" 2>/dev/null || true' EXIT
        managed=0
        for _ in $(seq 1 100); do
            if xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -q window; then managed=1; break; fi
            sleep 0.1
        done
        if [ "$managed" -ne 1 ]; then
            echo "no window manager claimed $display"; cat "$LOGS/$label.openbox"; exit 1
        fi
        setxkbmap -layout "$keymap"
        python3 /opt/verify/x11_input_verify.py "$@"
    ) >"$LOGS/$label.log" 2>&1 || rc=$?
    echo "$rc" >"$LOGS/$label.rc"
}

server_pass "hotkeys and drags" :91 24 us &
server_pass "keymap us" :92 24 us --keymap us &
server_pass "keymap de" :93 24 de --keymap de &
server_pass "keymap fr" :94 24 fr --keymap fr &
server_pass "visual 16" :95 16 us --visual &
server_pass "visual 15" :96 15 us --visual &
wait

total=0
for rc in "$LOGS"/*.rc; do
    log="${rc%.rc}.log"
    echo "--- $(basename "${rc%.rc}")"
    cat "$log"
    total=$((total + $(cat "$rc")))
done
exit "$total"
