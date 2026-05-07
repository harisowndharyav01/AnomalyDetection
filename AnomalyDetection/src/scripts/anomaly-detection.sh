#!/bin/sh

. /usr/lib/amx/scripts/amx_init_functions.sh

name="anomaly-detection"
pidfile="/var/run/anomaly-detection.pid"

log() {
    echo "[anomaly-detection] $1"
}

case "$1" in
    boot)
        process_start ${name} -D
        echo $! > "$pidfile"
        log "Anomaly Detection AMX process started from boot"
        ;;
    start)
        process_start ${name} -D
        echo $! > "$pidfile"
        log "Anomaly Detection AMX process started"
        ;;
    stop)
        process_stop ${name}
        ;;
    restart)
        $0 stop
        $0 start
        ;;
    status)
        if [ -f "$pidfile" ] && kill -0 $(cat "$pidfile") 2>/dev/null; then
            echo "$name is running (PID: $(cat "$pidfile"))"
        else
            echo "$name is not running"
            exit 1
        fi
        ;;
    *)
        echo "Usage: $0 [start|boot|stop|restart|status]"
        ;;
esac