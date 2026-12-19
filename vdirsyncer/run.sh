#!/bin/sh

VDIRSYNCER_CONFIG="/homeassistant/vdirsyncer/config"
SYNC_INTERVAL=60
VDIR_DIR="/homeassistant/vdirsyncer/vdirsync"
STOP_FILE="/homeassistant/vdirsyncer/stop"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1"
}

is_stopped() {
    if [ -f "$STOP_FILE" ]; then
        log "STOP file exists: $STOP_FILE - Pausing"
        return 0
    fi
    return 1
}

if [ ! -f "$VDIRSYNCER_CONFIG" ]; then
    log "ERROR: Config not found"
    exit 1
fi

if ! pairs=$(jq -er '
    select(.remaining_pairs | type == "array")
    | [.first_pair] + .remaining_pairs
    | select(all(.[]; type == "string" and test("\\A[A-Za-z0-9_][A-Za-z0-9_.-]*\\z")))
    | select(length == (unique | length))
    | .[]
' /data/options.json); then
    log "ERROR: Configure first_pair and remaining_pairs with unique pair names"
    exit 1
fi

set -f
# Validated names contain no whitespace. Preserve the configured order.
set -- $pairs
first=$1
shift

while true; do
    if ! is_stopped; then
        log "Sync $first..."
        python3 /guard.py -c "$VDIRSYNCER_CONFIG" sync "$first"
        if ! is_stopped; then
            log "Remove METHOD lines..."
            if [ -d "$VDIR_DIR" ]; then
                find "$VDIR_DIR" -type f -name "*.ics" -exec sed -i '/METHOD:/d' {} \;
            fi
            for pair do
                is_stopped && break
                log "Sync $pair..."
                python3 /guard.py -c "$VDIRSYNCER_CONFIG" sync "$pair"
            done
        fi
    fi
    sleep "$SYNC_INTERVAL"
done
