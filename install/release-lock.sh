# usage: . $0
id=acc
# Print only this engine's daemon and its calibration subshells, which inherit
# the daemon lock and can outlive their parent.
ng_daemon_holders() {
  local pid= command=
  for pid in $(pgrep -f '/accd.sh' 2>/dev/null); do
    [ "$pid" != "$$" ] || continue
    command=$(cat /proc/$pid/cmdline 2>/dev/null | tr '\000' ' ' | sed 's|^/system/bin/sh |sh |; s/ *$//')
    case "$command" in
      "sh /data/adb/vr25/acc/accd.sh"|"sh /data/adb/vr25/acc/accd.sh "*|"sh /data/adb/modules/acc/accd.sh"|"sh /data/adb/modules/acc/accd.sh "*|"sh /dev/.vr25/acc/accd.sh"|"sh /dev/.vr25/acc/accd.sh "*) echo "$pid";;
    esac
  done
}

# On TERM the daemon turns charging back on, which takes a few seconds (writes
# are repeated and verified). Killing it earlier leaves the phone not charging.
stop_daemon_holders() {
  local pid= child= n=0
  for pid in $(ng_daemon_holders); do
    kill -TERM "$pid" 2>/dev/null || :
    # The shell handles the signal only after its current command: end its wait.
    for child in $(pgrep -P "$pid" 2>/dev/null); do
      [ "$(cat /proc/$child/comm 2>/dev/null)" != sleep ] || kill -TERM "$child" 2>/dev/null || :
    done
  done
  while [ $n -lt 8 ] && [ -n "$(ng_daemon_holders)" ]; do
    sleep 1; n=$((n + 1))
    # Charging is on: what remains is only the daemon verifying it.
    [ $n -lt 3 ] || [ -s "$TMPDIR/.ng-input-paused" ] || break
  done
  for pid in $(ng_daemon_holders); do kill -KILL "$pid" 2>/dev/null || :; done
}

# The marker names the control ACC switched off and is removed when charging is
# turned on again. If it is still there, the daemon could not finish: write the
# ON values of that charging switch directly.
ng_restore_charging() {
  [ -s "$TMPDIR/.ng-input-paused" ] || return 0
  (
    trap - EXIT HUP INT TERM
    set +e; set -f
    cd /sys/class/power_supply/ || exit 1
    IFS= read -r node < "$TMPDIR/.ng-input-paused"
    node=${node%%::*}
    {
      sed -n 's/^chargingSwitch=(\(.*\)).*/\1/p' /data/adb/vr25/acc-data/config.txt
      cat "$TMPDIR/ch-switches"
    } 2>/dev/null | while IFS= read -r line; do
      case " $line " in *" $node "*) ;; *) continue;; esac
      set -- $line
      while [ $# -ge 3 ]; do
        case "$2" in
          */*) value=$(cat "$2" 2>/dev/null);;
          *) value=$(printf '%s' "$2" | sed 's/::/ /g');;
        esac
        if [ -f "$1" ] && [ -n "$value" ]; then
          [ -w "$1" ] || chmod u+w "$1" 2>/dev/null
          printf '%s\n' "$value" > "$1" && [ "$1" = "$node" ] && rm -f "$TMPDIR/.ng-input-paused"
        fi
        shift 3
      done
      [ -f "$TMPDIR/.ng-input-paused" ] || break
    done 2>/dev/null
    [ ! -f "$TMPDIR/.ng-input-paused" ]
  )
}
stop_daemon_holders
ng_restore_charging || :
mkdir -p "$TMPDIR"
timeout 5 flock "$TMPDIR/${id}.lock" true || return 1
