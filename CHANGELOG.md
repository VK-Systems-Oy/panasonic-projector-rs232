# Changelog

## 0.5.0

- Breaking change: replace five standalone sensors with player state and
  attributes, a picture mode select and per-call status responses.
- Add power, source selection, named remote keys, freeze, timer, waveform
  and 3D controls. Support lens memory, trigger outputs and gamma points.
- Check settings after writes and guard lamp startup, cooling and blanking.
- Update automations before upgrading: use `panasonic_projector.read_status`
  for fresh readings. See the README for the migration example.
- Known limitations: input may still be unavailable 11 seconds after startup.
  Rapid freeze or picture mode changes can require a later status check.

## 0.4.0

- Add Marketplace metadata, artwork and validation workflows.
- Check that the selected port opens on startup without sending a command.
- Block duplicate entries and report a deleted ESPHome proxy in Repairs.
- Keep existing entry IDs, entity IDs and polling preferences.

## 0.3.0

- Require consent for a single power inquiry before saving configuration.
- Verify the PT-AT6000E on hardware, including power replies in standby.
