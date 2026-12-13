# Changelog

## 1.0.4

### Fixes

- **Battery Level** no longer shows 0 % or a made-up 100 % when no battery is fitted. Ryobi reports `-1` for "no battery"; the sensor is now unknown in that case and has a `battery_present: false` attribute (`true` with a battery). Charge is reported in 25 % steps. Closes the long-standing 0 % report (#92). Confirmed on a GD200 with `ryobi-local-server`: -1 with the slot empty, 100 the moment a charged battery went in.
- With the local server, Battery Level and WiFi Signal are no longer filled in with 100 % and -55 dBm before the opener reports. They stay unknown until a real reading arrives.

### New

- **WiFi Signal** has `ssid` and `ip_address` attributes when the server provides them (`ryobi-local-server` 1.3.3). The GD200 sends its signal only when it connects to the server, so the value is the signal at the last connect.

### Testing

- Coverage for no battery, valid and invalid charge levels, pushed and polled updates, and Wi-Fi details including the cloud template's placeholder values.

## 1.0.3

### Fixes

- The WebSocket retries without an attempt limit after a disconnect, network failure, or HTTP 404, 408, 429, or 5xx handshake response. Retries start at five seconds and back off to at most two minutes between attempts. Commands fail while the connection is down.
- Reload the integration if the WebSocket stops after another handshake rejection (including HTTP 401) or an unexpected listener error.

## 1.0.2

### New (beta)

- **Cloud Mirror** diagnostic binary sensor for `ryobi-local-server` 1.3.2's beta `cloud_mirror` option, which keeps the Ryobi app working while the opener stays local (ryobi-local-server#25). It is on while the server's session to the Ryobi cloud is up, and its attributes show `status_only`, `last_error` and `since`.
- The sensor is created only when the server reports the option is on. With the Ryobi cloud, an older local server, or the option off (its default), nothing changes and no new entity appears. If the option is turned off later, the sensor becomes unavailable.

### Testing

- Coverage for the sensor's absence by default, connected and disconnected states, and malformed server data.

## 1.0.1

### New

- **Door Fault** binary sensor. It turns on when the opener reports a fault (code `4`, which the GD200 sends when the safety beam is tripped while the door is closing) or an unrecognized door state, stays on through reopening and retries, and clears when the opener confirms the door is closed. Reloading the integration or restarting Home Assistant resets it. The existing **Safety Sensor** still reports the beam on its own. Contributed by @baroldgene in #192. Thank you, Barry!
- Door position sensors: **Current Position** (raw travel units), **Percent Open**, and **Max Door Position** (the opener's stored upper limit, disabled by default). They update from both polling and WebSocket pushes. Contributed by @baroldgene in #193. Thank you again, Barry!
- With a local server, these need `ryobi-local-server` 1.3.1 or later, which decodes `doorPosition` and `maxDoorPosition` from the opener.

### Fixes

- An unrecognized `doorState` value now turns on Door Fault as well as reporting the cover as fault, so the two always agree.
- **Percent Open** reads 0% whenever the opener reports the door closed, and never goes above 100%. Openers can overshoot the stored limit by a unit (82 of 81) or settle at 1 when closed, as Barry found in testing.
- Position updates no longer overwrite the garage door's attributes. They arrive about every 1.5 seconds while the door moves.

### Improvements

- The **Garage Door** cover now shows how far open the door is (0-100%), using the same value as Percent Open.
- **Max Door Position** is a diagnostic entity, and the position sensors have icons.
- The README lists every switch, including **Vacation Mode**, which now also works in local mode with `ryobi-local-server` 1.3.1.

### Testing

- Polling and WebSocket coverage for the cover position, attribute handling, door faults (including unrecognized states and reset on a new client), valid and invalid position readings, the 0% closed reading and the 100% cap.

## 1.0.0

- Version numbering correction: this change was briefly numbered 0.9.10 on main (PR #185, merged but never tagged or released); it ships as 1.0.0 instead.
- Add the Home Assistant integration category `blinds_curtains` to the manifest, which covers garage doors and gates, so the integration is categorised correctly in Home Assistant and the Marketplace catalog. No functional change.

## 0.9.9

### Fixes

- Surface disconnected sockets, failed writes and reconnection errors as Home Assistant service errors instead of silently returning success.
- Preserve the last observed door state after command transmission; a socket write is not physical movement confirmation.

### Testing improvements

- Add offline WebSocket regressions for local/cloud URLs, authentication and subscription payloads, command serialization, disconnected sends, send failures, close handling, handshake rejection, retry backoff and retry exhaustion, malformed frames and API key redaction.
- Run Python CI tests once with coverage instead of twice.
- Keep pytest temporary files in a dedicated runner subdirectory rather than replacing the entire runner temporary root.
- Add a regression test for the CI execution and temporary-directory contract.
- Correct the test documentation's obsolete 100% coverage claim.

### Scope

Offline tests exercise command error propagation and mocked transport behavior. They do not contact Home Assistant, the cloud service or physical openers, and do not verify live control or telemetry. Live production diagnosis and attended actuation are separate acceptance steps.
