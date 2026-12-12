#!/system/bin/sh
# Temporary diagnostic recorder. No module, PMIC, IRQ, printk or policy writes.
PATH=/system/bin:/system/xbin:/sbin
export PATH
umask 077
read -r BOOT_ID < /proc/sys/kernel/random/boot_id
case "$BOOT_ID" in ''|*[!0-9a-f-]*) BOOT_ID="unknown-$$";; esac
RAM="/dev/x652-boot-logs/$BOOT_ID"
mkdir -p "$RAM" || exit 1
OUT=$RAM
PERSIST=
READER=
CHUNK=0
MAX_CHUNKS=16
DURATION=300
KMSG=0

uptime_s() { read -r up ignored < /proc/uptime; printf '%s\n' "${up%%.*}"; }
START=$(uptime_s)

choose_data()
{
    # Use only the real mounted userdata filesystem; never mount/remount it.
    while read -r dev mount type opts rest; do
        [ "$mount" = /data ] || continue
        case "$type" in ext4|f2fs) ;; *) continue;; esac
        case ",$opts," in *,rw,*) ;; *) continue;; esac
        free=$(df -k "$mount" 2>/dev/null | {
            read -r header; read -r device blocks used avail rest; printf '%s\n' "$avail";
        })
        case "$free" in ''|*[!0-9]*) continue;; esac
        [ "$free" -ge 32768 ] || continue
        base="$mount/x652-boot-logs"
        [ ! -L "$base" ] && [ ! -L "$base/$BOOT_ID" ] || continue
        mkdir -p "$base/$BOOT_ID" 2>/dev/null || continue
        PERSIST="$base/$BOOT_ID"
        return 0
    done < /proc/mounts
    return 1
}

stamp()
{
    printf 'uptime='; cat /proc/uptime
    printf 'boot_completed='; getprop sys.boot_completed
    printf 'system_server='; pidof system_server
    cat /proc/loadavg
}

stop_reader()
{
    if [ -n "$READER" ]; then
        kill "$READER" 2>/dev/null
        wait "$READER" 2>/dev/null
        READER=
    fi
}

persist_ram()
{
    [ -n "$PERSIST" ] || return
    for file in "$RAM"/*; do
        [ -f "$file" ] || continue
        cp "$file" "$PERSIST/" 2>/dev/null
    done
    printf '%s\n' "$PERSIST" > "$RAM/PERSISTED_TO"
}

finish()
{
    stop_reader
    printf 'finished_at=' >> "$OUT/status.txt"; cat /proc/uptime >> "$OUT/status.txt"
    cat /proc/modules > "$OUT/modules-final.txt" 2>&1
    cat /proc/mounts > "$OUT/mounts-final.txt"
    dmesg > "$OUT/dmesg-final.txt" 2> "$OUT/dmesg-final.stderr"
    if [ "$OUT" = "$RAM" ]; then
        choose_data && persist_ram
    fi
    [ -n "$PERSIST" ] && sync
}
trap 'finish; exit 0' TERM INT

cat /proc/version > "$RAM/version.txt"
cat /proc/cmdline > "$RAM/cmdline.txt"
cat /proc/mounts > "$RAM/mounts-start.txt"
printf 'start_uptime=%s\nram_limit=16_chunks_of_4096_shell_file_blocks\n' "$START" > "$RAM/status.txt"
if { exec 3< /dev/kmsg; } 2> "$RAM/open-kmsg.stderr"; then KMSG=1; fi
choose_data && { persist_ram; OUT=$PERSIST; }
printf 'reader_kmsg=%s\noutput=%s\n' "$KMSG" "$OUT" >> "$OUT/status.txt"
LAST_SAMPLE=0
while :; do
    NOW=$(uptime_s)
    [ "$((NOW - START))" -lt "$DURATION" ] || break
    if [ "$OUT" = "$RAM" ] && choose_data; then
        stop_reader
        persist_ram
        OUT=$PERSIST
        printf 'migrated_at=%s\n' "$NOW" >> "$OUT/status.txt"
        sync
    fi
    if [ "$KMSG" = 1 ] && { [ -z "$READER" ] || ! kill -0 "$READER" 2>/dev/null; }; then
        [ -n "$READER" ] && wait "$READER" 2>/dev/null
        [ "$CHUNK" -lt "$MAX_CHUNKS" ] || break
        CHUNK=$((CHUNK + 1))
        file=$(printf '%s/kmsg-%02d.log' "$OUT" "$CHUNK")
        # Shared fd3 retains the /dev/kmsg cursor across bounded cat processes.
        # mksh uses 512-byte file blocks; even a 1024-byte shell caps files at4MiB.
        (ulimit -f 4096 || exit 1; exec cat <&3) > "$file" 2>> "$OUT/reader.stderr" &
        READER=$!
        printf 'chunk=%s uptime=%s pid=%s\n' "$CHUNK" "$NOW" "$READER" >> "$OUT/status.txt"
    fi
    if [ "$((NOW - LAST_SAMPLE))" -ge 10 ]; then
        stamp >> "$OUT/state.txt" 2>&1
        [ "$KMSG" = 1 ] || (ulimit -f 4096; dmesg) > "$OUT/dmesg-latest.txt" 2>&1
        if [ "$OUT" != "$RAM" ]; then
            # Diagnostic I/O cost is intentional; preserve recent data across hangs.
            sync
            free=$(df -k "$OUT" 2>/dev/null | {
                read -r header; read -r device blocks used avail rest; printf '%s\n' "$avail";
            })
            case "$free" in ''|*[!0-9]*) break;; esac
            [ "$free" -ge 16384 ] || break
        fi
        LAST_SAMPLE=$NOW
    fi
    sleep 1
done
finish
exit 0
