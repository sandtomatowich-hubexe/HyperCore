#!/system/bin/sh
B=/sys/class/power_supply/battery
[ -e "$B/bypass_charging" ] || { echo "This kernel has no bypass charging node"; exit 1; }
[ "$(cat $B/bypass_charging_supported)" = 1 ] || { echo "Charger driver does not support it"; exit 1; }

if [ "$(cat $B/bypass_charging)" = 1 ]; then new=0; else new=1; fi
echo $new > "$B/bypass_charging" || { echo "Write failed"; cat $B/bypass_charging_diagnostics; exit 1; }

[ $new = 1 ] && echo "Bypass ON" || echo "Bypass OFF"
sleep 5
echo "active:  $(cat $B/bypass_charging_active)"
echo "status:  $(cat $B/status)"
echo "current: $(cat $B/current_now)"
cat $B/bypass_charging_diagnostics
