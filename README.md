# PipSpool Slot Sync

An OrcaSlicer plugin that puts the right [PipSpool](https://github.com/Gadonk/pipspool-orcaslicer) profile into each filament slot, based on the spool actually loaded in each tool of a Moonraker printer.

It is a fork of [DIEHARDave/orca_spoolman_presets](https://github.com/DIEHARDave/orca_spoolman_presets), changed for a setup where PipSpool owns the filament profiles:

- **It matches PipSpool profiles by spool ID.** The lane holds spool 42, so the slot gets `(#42) … - PipSpool`. This uses the same rule PipSpool uses to recognize its own profiles: `(#<id>)` appears exactly once and the name ends in ` - PipSpool`. Your naming template doesn't matter.
- **It never creates presets.** The original's "Create missing presets" feature is removed, and so is the code that writes preset bundles.
- **It still works when Spoolman is unreachable.** PipSpool matching needs only the `spool_id` in `lane_data`.

## How a slot's preset is chosen

1. The `orca_preset` extra field on the spool, then on its filament. This is an explicit override.
2. **The spool's PipSpool calibration for the selected printer**, if you made one with PipSpool 3's *Sync printer/nozzle calibration* (`(#42) <printer> 0.4 mm - PipSpool calibration …`). Orca's own compatibility check decides whether it fits the printer and nozzle. If more than one fits, the plugin uses the ordinary profile and says so.
3. **The PipSpool profile for the spool.** If that profile exists but is hidden or not compatible with the selected printer, the plugin reports it instead of guessing.
4. Otherwise, the original's name match (`<vendor> <filament name>` against your presets), labeled "no PipSpool profile" so you can tell.

**Tools without a spool go back to a generic profile** (`Generic PLA` for your printer), so a slot never keeps the profile of a spool that is gone. A slot that already holds a generic profile is left alone. The number of tools comes from the printer preset's nozzles; extra filament slots you add by hand on a single-tool printer aren't touched.

The plugin also sets each slot's color from its lane where Orca allows it. OrcaSlicer 2.5.3 doesn't offer that to plugins, so there the colors come from Orca's own **Synchronize filament list**.

## Requirements

- An OrcaSlicer build with Python plugins (2.5 alpha / nightly or later).
- Moonraker `lane_data` with a `spool_id` per lane, written by [spooltag](https://github.com/HappyPants9999/spooltag) (NFC scans), Happy Hare, AFC or similar.
- Moonraker with a `[spoolman]` section. Spoolman is reached only through `/server/spoolman/proxy`.
- PipSpool synchronized, and OrcaSlicer restarted after PipSpool adds profiles.

## Install

1. If the original Orca Spoolman Presets plugin is installed, uninstall it first.
2. In OrcaSlicer, open **Plugins → Install local plugin** and pick `orca_spoolman_presets.py`. If you're replacing an older version, install it over that one and restart OrcaSlicer.
3. Open the new **Slot Sync** tab (next to Prepare, Preview… and PipSpool). With your printer preset selected, enter its Moonraker URL (for example `http://192.168.1.50:7125`) and click **Save for this printer**. Repeat for each printer: the URL is stored per Orca printer preset.
4. If Orca asks whether the plugin may start a background thread, allow it (or later under **Plugins → Permissions**). Syncs run on that thread so the slicer never waits on the network.

## Use

1. On a multi-tool printer, press Orca's own **Synchronize filament list** first. This sets the slot count and colors.
2. In the **Slot Sync** tab, press **Sync slots from printer**.

The selections are ordinary slot choices in the project, exactly as if you had picked them by hand.

The original window is still there too: **Plugins**, expand **PipSpool Slot Sync**, run it. It keeps its own single Moonraker URL.

### Automatic sync

Tick **Sync slots on their own when I pick a printer or start a new project** in the Slot Sync tab. Then, 1.5 seconds after you pick a printer preset or start a new project, the plugin syncs the slots from that printer's saved Moonraker URL. Printers without a saved URL are skipped (the tab says so). It does not run when you pick a filament or open a saved project, so a project keeps the slots it was saved with.

Auto-sync replaces whatever was in a slot at those moments, including a profile you picked by hand. PipSpool calibrations for the selected printer are picked automatically, so they survive it. It is off by default.

## Development

```
python -m unittest discover -s tests
```

`tests/test_plugin.py` drives the tab and the automatic sync through a simulated `orca` module; nothing there needs OrcaSlicer.

## License

GPL-3.0, as the original. See [LICENSE](LICENSE).
