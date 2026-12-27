# Ryobi GDO Home Assistant integration

This repository is the Home Assistant client. The LAN emulator lives in `catduckgnaf/ryobi-local-server`. Do not assume users update both at once.

## Trace the change

Start in `custom_components/ryobi_gdo/`. Check `api.py` for protocol behavior, `coordinator.py` for refreshed state, `config_flow.py` for setup and `cover.py` for the door entity.

- Keep existing entry and entity identifiers stable. Test an existing configuration as well as a new entry when changing setup.
- A command response is not proof of door position. Cover delayed updates, connection loss and recovery with mocked responses. Never move a real door as part of a test.
- Use synthetic device IDs and credentials. Do not include household logs or camera images in fixtures.

## Verification

Follow [CONTRIBUTING.md](CONTRIBUTING.md) and `.github/workflows/py-test.yml` for setup. In the prepared test environment, run `pytest -q tests` and `./scripts/check_dirty`. Check the separate lint, HACS and Hassfest workflows for packaging changes.

Use the repository's PR template. Distinguish simulated results from any actual Home Assistant testing. A code change does not require a live installation or restart.
