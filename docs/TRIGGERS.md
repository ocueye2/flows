# Triggers — how they work, efficiently

## The idea

Don't poll. Subscribe.

The v0.1.0 daemon polled: every 5 s it read sysfs and spawned
`nmcli`. That works everywhere, but it wakes the CPU 17,280 times a
day when nothing happens, spawns a subprocess per check, and still
notices a plug-in up to 5 s late.

The efficient path (what `flowsd` now does when it can) is event-driven:

| Trigger | Efficient source | Why |
|---|---|---|
| Charging starts/stops | UPower `PropertiesChanged` over D-Bus | Fires the instant it happens, zero wake-ups when idle |
| Wi-Fi joins/leaves | NetworkManager `StateChanged` over D-Bus | Same — plus the SSID from the signal is the cheap, reliable "at home" signal |
| Location arrives/leaves | GeoClue 2 `LocationUpdated` over D-Bus | Only when the position actually changes |
| Time of day | Sleep until the exact next due time | Computed with `seconds_until_next_time_trigger()` — no 5 s clock checks |
| File changes | inotify (Phase 2) | Same pattern: kernel wakes you |

Debounce (5 s for charging) still applies — a flaky cable must hold
steady past the debounce before the automation fires. Edge detection
is identical on both paths, so switching between them changes nothing
about *when* an automation runs, only *how much work* the daemon does
while waiting.

## Fallback

When Gio / D-Bus is unavailable (a minimal system, the sandbox),
`flowsd` falls back to the 5 s poller, and to sleeping until the next
time trigger (capped at 60 s) instead of a fixed 5 s loop. It still
works — just less efficiently. The daemon logs which path it took at
startup, so you can tell.

## "At home": Wi-Fi beats location

GeoClue over Wi-Fi is coarse — that's why places default to a 150 m
radius. For "at home", the Wi-Fi SSID condition is more reliable and
cheaper than location: NetworkManager already knows it, no location
permission needed, and it fires instantly. The Gallery starter offers
both; the design doc recommends defaulting the condition to Wi-Fi at
home, location everywhere else.
