#!/system/bin/sh
# This blocking KernelSU phase must return immediately. Never await boot completion.
umask 077
BB=/data/adb/ksu/bin/busybox
WORKER=/data/adb/x652-boot-capture.sh
ROOT=/data/x652-boot-logs
[ -x "$BB" ] && [ -f "$WORKER" ] || exit 0
[ ! -L "$ROOT" ] || exit 0
mkdir -p "$ROOT" || exit 0
"$BB" setsid "$BB" sh "$WORKER" </dev/null >> "$ROOT/launcher.log" 2>&1 &
exit 0
