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

log "Started (stop file: $STOP_FILE)"

while true; do
    if is_stopped; then
        sleep "$SYNC_INTERVAL"
        continue
    fi
    
    log "=== CYCLE START ==="
    
    log "Sync yafs..."
    vdirsyncer -c "$VDIRSYNCER_CONFIG" sync "yafs"
    
    if is_stopped; then
        log "Stopped during cycle"
        sleep "$SYNC_INTERVAL"
        continue
    fi
    
    log "Remove METHOD lines..."
    [ -d "$VDIR_DIR" ] && find "$VDIR_DIR" -type f -name "*.ics" -exec sed -i '/METHOD:/d' {} \;
    
    if is_stopped; then
        log "Stopped during cycle"
        sleep "$SYNC_INTERVAL"
        continue
    fi
    
    log "Sync ncfs..."
    vdirsyncer -c "$VDIRSYNCER_CONFIG" sync "ncfs"
    
    if is_stopped; then
        log "Stopped during cycle"
        sleep "$SYNC_INTERVAL"
        continue
    fi
    
    log "Sync cism_nc..."
    vdirsyncer -c "$VDIRSYNCER_CONFIG" sync "cism_nc"
    
    if is_stopped; then
        log "Stopped during cycle"
        sleep "$SYNC_INTERVAL"
        continue
    fi
    
    log "Sync gnc..."
    vdirsyncer -c "$VDIRSYNCER_CONFIG" sync "gnc"
    
    log "=== CYCLE COMPLETE ==="
    log "Sleeping ${SYNC_INTERVAL}s"
    
    sleep "$SYNC_INTERVAL"
done