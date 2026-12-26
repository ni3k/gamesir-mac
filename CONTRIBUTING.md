# Contributing

Thanks for helping improve GameSir Mac!

## Reporting issues

- Use the **Bug report** or **Experimental controller support** issue template.
- Attach a debug log captured with `gamesir-mac --debug --new` whenever possible.
- Never post passwords, upload credentials or unrelated personal data. Debug logs redact launch tokens, but may contain controller MAC/Bluetooth addresses and local paths.

## Testing controllers

- Try **Demo mode** first: `PYTHONPATH=src python3 -m gamesir_mac.cli --demo`.
- For experimental controllers, note the model, USB PID, connection type and mode, plus what works (Test, vibration, firmware) and what fails.
- Protocol notes and byte captures are welcome — see `docs/PROTOCOL.md` and `docs/SOURCES.md`.

## Development

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
node --check src/gamesir_mac/web/app.js
```

Please keep safety rails intact:

- Never write to a shared PID before identifying the controller (Super Nova vs Tarantula Pro on `0x103E`).
- Keep writes verified with read-back and rollback.
- Do not add firmware flashing/update mode.
- Do not bundle GameSir code, assets or firmware.

By contributing, you agree your changes are licensed under **AGPL-3.0-or-later**.
