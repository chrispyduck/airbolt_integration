# Airbolt Integration

[![GitHub Release][releases-shield]][releases]
[![GitHub Activity][commits-shield]][commits]
[![License][license-shield]](LICENSE)

![Project Maintenance][maintenance-shield]

Integrates [Airbolt](https://theairbolt.com/) GPS tracker devices.

## Features

* A device tracker for each GPS tracker on your account
* Push updates: location and device changes arrive over the same websocket the Airbolt dashboard uses. The integration also refreshes hourly as a backup, and polls every 5 minutes while the websocket is down
* Sensors for last seen time, reported address, battery percentage (estimated from observations), modem voltage and temperature, reporting interval, subscription status, accelerometer settings and more. eSIM sensors are disabled by default
* A button that asks a tracker to report its location now
* Settings you can change from Home Assistant. These change the real tracker:
  * Tracking mode (Auto or Custom)
  * Operating mode (Responsiveness or Battery Life)
  * Location update interval
  * GPS, WiFi and backup (cell) location sources

While a tracker is in Auto mode, Airbolt manages the update interval and location sources, so changing them in Home Assistant returns an error. Backup location needs GPS: turning it on also turns GPS on, and turning GPS off also turns it off.

## Requirements

* Home Assistant 2026.12.0 or later
* An Airbolt account with at least one registered GPS tracker

## Installation

### HACS

1. In HACS, open the menu and choose "Custom repositories".
1. Add `https://github.com/chrispyduck/airbolt_integration` with the type "Integration".
1. Download "Airbolt GPS" and restart Home Assistant.

### Manual

1. Download `airbolt.zip` from the [latest release][releases].
1. Extract it into `custom_components/airbolt/` in your Home Assistant configuration directory (where `configuration.yaml` is). Create the folders if they do not exist.
1. Restart Home Assistant.

## Configuration

In Home Assistant, go to "Settings" -> "Devices & services", choose "Add integration", search for "Airbolt" and enter your Airbolt username and password.

## Development

The repository includes a dev container. To run the tests and lint checks (Python 3.14):

```bash
pip install -r requirements.txt -r requirements_test.txt
pytest
ruff check .
ruff format . --check
```

## Contributions are welcome!

If you want to contribute to this please read the [Contribution guidelines](CONTRIBUTING.md)

***

[commits-shield]: https://img.shields.io/github/commit-activity/y/chrispyduck/airbolt_integration.svg?style=for-the-badge
[commits]: https://github.com/chrispyduck/airbolt_integration/commits/main
[discord]: https://discord.gg/Qa5fW2R
[discord-shield]: https://img.shields.io/discord/330944238910963714.svg?style=for-the-badge
[exampleimg]: example.png
[license-shield]: https://img.shields.io/github/license/chrispyduck/airbolt_integration.svg?style=for-the-badge
[maintenance-shield]: https://img.shields.io/badge/maintainer-chrispyduck-blue.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/chrispyduck/airbolt_integration.svg?style=for-the-badge
[releases]: https://github.com/chrispyduck/airbolt_integration/releases
