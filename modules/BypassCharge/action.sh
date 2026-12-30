#!/system/bin/sh
P=${P:-/sys/class/power_supply}
B=$P/battery
[ -e "$B/bypass_charging" ] || { echo "This kernel has no bypass charging node"; exit 1; }

F=${F:-${0%/*}/wanted}
if [ -f "$F" ]; then new=0; rm -f "$F"; else new=1; fi
echo $new > "$B/bypass_charging" || { echo "Write failed"; cat $B/bypass_charging_diagnostics; exit 1; }
[ $new = 1 ] && touch "$F"
[ $new = 1 ] && echo "Turning bypass ON..." || echo "Turning bypass OFF..."
sleep ${WAIT:-20}

smart=$(cat $B/smart_chg)
cur=$(cat $P/bms/current_now)
echo "smart_chg: $smart"
echo "current:   $((cur / 1000)) mA (minus = charging)"

# status/active do not update on stock HyperOS, so judge by the current
if [ "$cur" -lt -100000 ]; then echo "Result: battery is CHARGING"
elif [ "$cur" -le 100000 ]; then echo "Result: battery is IDLE (bypass holding)"
else echo "Result: battery is DRAINING"
fi
