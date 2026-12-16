"""The Slot Sync tab and automatic sync, driven through a simulated `orca` module."""
import json
import os
import sys
import time
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import orca_spoolman_presets as osp  # noqa: E402

PIP_NAME = "(#5) Overture ABS Basic Black - PipSpool"


class Preset:
    def __init__(self, name, compatible=True):
        self.name, self.is_default, self.is_system, self.bundle_id = name, False, False, ""
        self.is_compatible, self.is_visible = compatible, True


class FakeOrca:
    """Just enough of OrcaSlicer's plugin API for the plugin's classes."""

    def __init__(self, printer="Little Bastard 0.4 nozzle", slots=("Generic ABS",)):
        self.printer = printer
        self.nozzles = "0.4"
        self.slots = list(slots)
        self.presets = [Preset("Generic ABS"), Preset(PIP_NAME)]
        self.selected, self.colors, self.registered, self.permissions = [], [], [], []
        fake = self

        class Base:
            def __init__(self):
                self._stored = ""
                self.posted = []

            def get_config(self):
                return self._stored

            def save_config(self, text):
                self._stored = text

            def post_message(self, data):
                self.posted.append(data)

        class Update:
            def __init__(self, slot, name):
                self.slot, self.name = slot, name

            def commit(self):
                fake.selected.append((self.slot, self.name))
                fake.slots[self.slot - 1] = self.name

        class Filaments:
            def size(self):
                return len(fake.presets)

            def preset(self, i):
                return fake.presets[i]

        class Bundle:
            filaments = Filaments()

            def current_printer_preset(self):   # a PresetBundle method, as in Orca
                if fake.printer is None:
                    raise AttributeError("no printer")
                return types.SimpleNamespace(name=fake.printer, config_value=lambda key: fake.nozzles)

            def current_filament_preset_names(self):
                return list(fake.slots)

        self.module = types.SimpleNamespace(
            script=types.SimpleNamespace(ScriptPluginCapabilityBase=Base),
            pages=types.SimpleNamespace(PagesPluginCapabilityBase=Base),
            plugin=lambda cls: cls,
            base=object,
            register_capability=self.registered.append,
            request_permissions=lambda **kw: self.permissions.append(kw),
            host=types.SimpleNamespace(
                preset_bundle=Bundle,
                preset=types.SimpleNamespace(filament=types.SimpleNamespace(
                    begin_update=Update,
                    set_slot_color=lambda slot, colors: fake.colors.append((slot, colors[0])))),
            ),
        )


class FakeMoonraker(osp.Moonraker):
    lanes = {"T0": {"lane": "0", "spool_id": 5, "material": "ABS", "color": "#121D24"}}
    calls = []

    def lane_data(self):
        FakeMoonraker.calls.append(self.url)
        return self.lanes

    def spoolman(self, path):
        return {"filament": {"name": "ABS Basic Black", "vendor": {"name": "Overture"}}}


def event(name):
    return types.SimpleNamespace(name=name)


class SlotSyncTabTest(unittest.TestCase):
    def setUp(self):
        self.orca = FakeOrca()
        self.real_moonraker, osp.Moonraker = osp.Moonraker, FakeMoonraker
        self.real_delay, osp.AUTO_SYNC_DELAY = osp.AUTO_SYNC_DELAY, 0.01
        FakeMoonraker.calls = []
        _, page_class, plugin_class = osp.build_plugin(self.orca.module)
        plugin_class().register_capabilities()
        self.page = page_class()

    def tearDown(self):
        osp.Moonraker = self.real_moonraker
        osp.AUTO_SYNC_DELAY = self.real_delay

    def wait_for(self, predicate, timeout=2.0):
        end = time.time() + timeout
        while time.time() < end:
            if predicate():
                return True
            time.sleep(0.01)
        self.fail("timed out")

    def last(self):
        return self.page.posted[-1]

    def test_registers_tab_and_script_and_asks_for_a_thread(self):
        self.assertEqual(len(self.orca.registered), 2)
        self.assertIn({"threading": True}, self.orca.permissions)
        self.assertEqual(self.page.get_name(), "Slot Sync")
        self.assertIn("Sync slots from printer", self.page.get_ui())

    def test_url_is_saved_per_printer(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125/"})
        self.assertEqual(self.last()["url"], "http://little-bastard:7125")
        self.assertEqual(self.last()["printer"], "Little Bastard 0.4 nozzle")
        self.orca.printer = "Spectacular Bastard"
        self.page.on_message({"command": "init"})
        self.assertEqual(self.last()["url"], "")                      # other printer: none yet
        self.page.on_message({"command": "save_url", "url": "http://sv08:7125"})
        config = json.loads(self.page.get_config())
        self.assertEqual(config["printers"], {"Little Bastard 0.4 nozzle": "http://little-bastard:7125",
                                              "Spectacular Bastard": "http://sv08:7125"})

    def test_bad_url_is_refused(self):
        self.page.on_message({"command": "save_url", "url": "little-bastard"})
        self.assertIn("Moonraker URL", self.last()["error"])

    def test_sync_button_selects_pipspool_profile_on_a_background_thread(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125"})
        self.page.on_message({"command": "sync", "url": "http://little-bastard:7125"})
        self.wait_for(lambda: "sync" in self.last())
        busy = [i for i, m in enumerate(self.page.posted) if m.get("busy")]
        done = [i for i, m in enumerate(self.page.posted) if "sync" in m]
        self.assertTrue(busy and busy[-1] < done[-1])                # "Working…" never lands after the result
        self.assertEqual(self.orca.selected, [(1, PIP_NAME)])
        self.assertEqual(self.orca.colors, [(1, "#121D24")])
        self.assertEqual(self.last()["sync"][0]["status"], "Selected (PipSpool), color set")
        self.assertIn("1 slot(s) changed", self.last()["message"])

    def test_sync_follows_the_calibration_of_the_selected_printer(self):
        cal = "(#5) Little Bastard 0.4 nozzle 0.4 mm - PipSpool calibration 0123456789abcdef"
        self.orca.presets.append(Preset(cal))
        self.page.on_message({"command": "sync", "url": "http://little-bastard:7125"})
        self.assertTrue(self.wait_for(lambda: self.orca.selected))
        self.assertEqual(self.orca.selected, [(1, cal)])
        self.assertTrue(self.wait_for(lambda: "sync" in self.last()))
        self.orca.presets[-1].is_compatible = False          # another printer selected
        self.page.on_message({"command": "sync", "url": "http://sv08:7125"})
        self.assertTrue(self.wait_for(lambda: len(self.orca.selected) == 2))
        self.assertEqual(self.orca.selected[-1], (1, PIP_NAME))

    def test_tools_without_a_spool_go_back_to_generic(self):
        generic = Preset("Generic PLA @System")
        generic.is_system = True
        self.orca.presets += [generic, Preset("(#6) Bambu Lab PLA Basic - PipSpool")]
        self.orca.slots[:] = ["(#6) Bambu Lab PLA Basic - PipSpool"] * 3
        self.orca.nozzles = "0.4,0.4,0.4"
        self.page.on_message({"command": "sync", "url": "http://sv08:7125"})
        self.assertTrue(self.wait_for(lambda: "sync" in self.last()))
        self.assertEqual(self.orca.slots, [PIP_NAME, "Generic PLA @System", "Generic PLA @System"])
        self.assertIn("3 slot(s) changed", self.last()["message"])

    def test_sync_without_url_reports(self):
        self.page.on_message({"command": "sync", "url": ""})
        self.assertIn("Moonraker URL", self.last()["error"])
        self.assertEqual(self.orca.selected, [])

    def test_auto_sync_on_printer_selection(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125"})
        self.page.on_message({"command": "auto", "enabled": True})
        self.assertTrue(self.last()["auto"])
        self.page.on_lifecycle_event(event("PresetSelected"), types.SimpleNamespace(msg="printer", name="x"))
        self.wait_for(lambda: self.orca.selected)
        self.assertEqual(self.orca.selected, [(1, PIP_NAME)])
        self.wait_for(lambda: self.page._last.startswith("Last auto-sync (Little Bastard"))

    def test_auto_sync_off_by_default_and_ignores_other_events(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125"})
        self.page.on_lifecycle_event(event("PresetSelected"), types.SimpleNamespace(msg="printer"))
        self.page.on_message({"command": "auto", "enabled": True})
        self.page.on_lifecycle_event(event("PresetSelected"), types.SimpleNamespace(msg="filament"))
        self.page.on_lifecycle_event(event("ProjectOpened"), types.SimpleNamespace(msg=""))
        time.sleep(0.1)
        self.assertEqual(FakeMoonraker.calls, [])

    def test_auto_sync_new_project_and_debounce(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125"})
        self.page.on_message({"command": "auto", "enabled": True})
        for _ in range(5):
            self.page.on_lifecycle_event(event("NewProject"), types.SimpleNamespace())
        self.wait_for(lambda: FakeMoonraker.calls)
        time.sleep(0.1)
        self.assertEqual(len(FakeMoonraker.calls), 1)

    def test_auto_sync_skips_printer_without_url(self):
        self.page.on_message({"command": "auto", "enabled": True})
        self.orca.printer = "Fancy Bastard"
        self.page.on_lifecycle_event(event("PresetSelected"), types.SimpleNamespace(msg="Printer"))
        self.wait_for(lambda: "skipped" in self.page._last)
        self.assertIn("Fancy Bastard", self.page._last)
        self.assertEqual(FakeMoonraker.calls, [])

    def test_thread_refused_is_explained(self):
        self.page.on_message({"command": "save_url", "url": "http://little-bastard:7125"})
        real = osp.threading.Thread

        class Refused(real):
            def start(self):
                raise PermissionError("no")
        osp.threading.Thread = Refused
        try:
            self.page.on_message({"command": "sync", "url": "http://little-bastard:7125"})
        finally:
            osp.threading.Thread = real
        self.assertIn("Permissions", self.last()["error"])


    def test_printer_name_comes_from_the_bundle_or_the_event(self):
        self.page.on_message({"command": "init"})
        self.assertEqual(self.last()["printer"], "Little Bastard 0.4 nozzle")
        self.orca.printer = None                                   # bundle can't tell
        self.page.on_lifecycle_event(event("PresetSelected"), types.SimpleNamespace(msg="printer", name="Fancy Bastard"))
        self.assertEqual(self.last()["printer"], "Fancy Bastard")  # the tab updates right away
        self.page.on_message({"command": "save_url", "url": "http://p1s:7125"})
        self.assertEqual(json.loads(self.page.get_config())["printers"], {"Fancy Bastard": "http://p1s:7125"})


class HelperTest(unittest.TestCase):
    def test_event_names(self):
        self.assertEqual(osp.event_name(event("NewProject")), "NewProject")
        self.assertEqual(osp.event_name("LifecycleEvent.PresetSelected"), "PresetSelected")

    def test_tab_config(self):
        self.assertEqual(osp.tab_config(""), {"printers": {}, "auto_sync": False})
        self.assertEqual(osp.tab_config("not json"), {"printers": {}, "auto_sync": False})
        self.assertEqual(osp.tab_config('{"printers": {"A": "http://a:7125", "B": ""}, "auto_sync": 1}'),
                         {"printers": {"A": "http://a:7125"}, "auto_sync": True})


if __name__ == "__main__":
    unittest.main()
