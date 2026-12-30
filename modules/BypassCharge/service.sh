#!/system/bin/sh
# Re-apply bypass if the battery starts charging again while the user wants it on (for example after a replug)
P=${P:-/sys/class/power_supply}
B=$P/battery
F=${F:-${0%/*}/wanted}
rm -f "$F"   # always off after a reboot

while :; do
  sleep ${STEP:-10}
  [ -f "$F" ] || continue
  cur=$(cat $P/bms/current_now 2>/dev/null) || continue
  [ "$cur" -lt -100000 ] || continue
  echo 0 > $B/bypass_charging
  sleep ${GAP:-2}
  [ -f "$F" ] && echo 1 > $B/bypass_charging
  sleep ${HOLD:-60}
done
