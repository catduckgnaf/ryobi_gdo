# Ryobi Garage Door Opener (GDO) Integration for Home Assistant

[![HACS Badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/v/release/catduckgnaf/ryobi_gdo?style=for-the-badge)](https://github.com/catduckgnaf/ryobi_gdo/releases)
[![License](https://img.shields.io/github/license/catduckgnaf/ryobi_gdo?style=for-the-badge)](LICENSE.md)

A Home Assistant custom component integration to control and monitor the **Ryobi Ultra-Quiet Garage Door Opener (GD200 / GD201 / GD125)** and its modular accessories via real-time WebSocket push updates and cloud API.

---

## ✨ Features

- 🚪 **Cover Entity**: Full open, close, opening, and closing states with real-time feedback.
- 💡 **Light Control**: Native light entity to control the overhead LED light.
- 🔋 **Battery Monitoring**: Battery charge level sensor for the backup battery module.
- 📶 **Wi-Fi Signal**: Diagnostic Wi-Fi RSSI strength sensor.
- 🛡️ **Safety & Motion Sensors**: Safety beam obstruction sensor, built-in motion detection, and vacation mode sensors.
- 🔌 **Modular Accessories**: Dynamic support for Ryobi plug-in modules (Inflator switch, Park Assist laser, Bluetooth Speaker & Mic, Fan).
- ⚡ **Real-Time Push**: Persistent WebSocket connection with automatic exponential backoff reconnection for instant state updates.
- ⚙️ **Modern Config Flow**: Easy setup via the Home Assistant UI with friendly opener names and unique ID protection.

---

## 📦 Installation

### Option 1: Via HACS (Recommended)

1. Open **HACS** in your Home Assistant dashboard.
2. Click the three dots in the top right corner and choose **Custom repositories**.
3. Paste `https://github.com/catduckgnaf/ryobi_gdo` and select Category **Integration**.
4. Click **Download**, then restart Home Assistant when prompted.

### Option 2: Manual Installation

1. Download the latest release `.zip` from [Releases](https://github.com/catduckgnaf/ryobi_gdo/releases).
2. Extract and copy the `custom_components/ryobi_gdo` directory into your Home Assistant `config/custom_components/` folder.
3. Restart Home Assistant.

---

## ⚙️ Configuration

1. In Home Assistant, navigate to **Settings** > **Devices & Services**.
2. Click **Add Integration** and search for **Ryobi Garage Door Opener**.
3. Enter your Ryobi account username and password.
4. Select the Garage Door Opener you want to integrate from the dropdown.

---

## Local server

The [Ryobi GDO Local Server add-on](https://github.com/catduckgnaf/ryobi-local-server) includes the DNS server this integration needs. It answers `tti.tiwiconnect.com` with your Home Assistant machine. Point the router's LAN DNS at that machine, confirm with `nslookup tti.tiwiconnect.com`, then set **Host** on this integration to `http://tti.tiwiconnect.com`.

The `http://` is required. Without it this integration uses HTTPS and rejects the certificate the add-on generates. DNS is still what turns the name into your machine. Full steps are in the add-on documentation.


---

## 🛠️ Supported Entities

| Platform | Entity | Description |
| :--- | :--- | :--- |
| `cover` | **Garage Door** | Open/close and state monitoring; shows the door's position (0-100%) when the opener reports it |
| `light` | **Light** | Overhead garage light on/off |
| `sensor` | **Battery** | Battery charge percentage (if backup charger installed) |
| `sensor` | **Wi-Fi Signal** | Signal strength (dBm) |
| `sensor` | **Max Door Position** | Raw upper travel limit, disabled by default |
| `sensor` | **Current Position** | Raw position reported by the opener |
| `sensor` | **Percent Open** | Current position as a percentage of the reported upper limit, capped at 100%; reads 0% when the opener reports the door closed |
| `binary_sensor` | **Motion** | Built-in motion sensor detection |
| `binary_sensor` | **Safety Sensor** | Laser/safety beam obstruction status |
| `binary_sensor` | **Door Fault** | Turns on when the opener reports a fault (or an unrecognized door state) and clears on confirmed closure, integration reload, or Home Assistant restart |
| `binary_sensor` | **Vacation Mode** | Vacation lockout switch state |
| `binary_sensor` | **Park Assist Laser** | Laser module status |
| `binary_sensor` | **Bluetooth Speaker** | Bluetooth speaker connection |
| `binary_sensor` | **Server Connection** | Cloud WebSocket link health |
| `binary_sensor` | **Cloud Mirror** | Beta. Only with `ryobi-local-server` 1.3.2+ and its `cloud_mirror` option on: whether the server's session to the Ryobi cloud (which keeps the Ryobi app working) is up |
| `fan` | **Fan / Fan 2** | Fan on/off and three-step speed control |
| `switch` | **Inflator** | Air compressor module control |
| `switch` | **Park Assist Laser** | Park assist laser on/off |
| `switch` | **Bluetooth Speaker** | Bluetooth speaker on/off |
| `switch` | **Microphone** | Bluetooth speaker microphone on/off |
| `switch` | **Vacation Mode** | Locks out the wall keypad; works with the cloud and with `ryobi-local-server` 1.3.1 or later |

---

## 🐞 Issues and Contributions

If you encounter any issues, please report them on the [GitHub Issue Tracker](https://github.com/catduckgnaf/ryobi_gdo/issues).

For questions and chat, join the **Print Handy Discord server**: [discord.gg/mT2Ht3nqZu](https://discord.gg/mT2Ht3nqZu) — this integration has its own **#ryobi-gdo** channel there (under HA-Integrations).
