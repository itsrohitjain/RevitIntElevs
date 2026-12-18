# -*- coding: utf-8 -*-
"""CPython tests for settings parsing / unit conversion and view names."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src", "IntElevs.extension", "lib"))

from cs_roomelev import geometry as g  # noqa: E402
from cs_roomelev import settings as s  # noqa: E402


def ui_raw(unit):
    """DEFAULTS as the dialog would show them in `unit`."""
    raw = dict(s.DEFAULTS)
    for k in s.DIST_KEYS:
        raw[k] = s.mm_to_display(raw[k], unit)
    return raw


class TestUnits(unittest.TestCase):
    def test_mm_roundtrip(self):
        cfg, saved = s.parse(ui_raw("mm"), "mm")
        self.assertAlmostEqual(cfg["offset"] * 304.8, 0)
        self.assertAlmostEqual(cfg["far_clip"] * 304.8, 300)
        self.assertAlmostEqual(cfg["view_gap"] * 304.8, 10)
        self.assertEqual(saved["offset_mm"], "0")

    def test_inches(self):
        raw = ui_raw("in")
        self.assertEqual(raw["far_clip_mm"], "11.811")    # 300 mm shown in inches
        raw["view_gap_mm"] = "1"                          # user types 1 inch
        cfg, saved = s.parse(raw, "in")
        self.assertAlmostEqual(cfg["view_gap"], 1 / 12.0)
        self.assertEqual(saved["view_gap_mm"], "25.4")    # stored in mm

    def test_bad_number(self):
        raw = ui_raw("mm")
        raw["room_gap_mm"] = "abc"
        with self.assertRaises(s.SettingsError):
            s.parse(raw, "mm")

    def test_custom_prefix_required(self):
        raw = ui_raw("mm")
        raw["name_source"] = "Custom prefix"
        raw["name_prefix"] = "  "
        with self.assertRaises(s.SettingsError):
            s.parse(raw, "mm")
        raw["name_prefix"] = "Kitchen:1"
        with self.assertRaises(s.SettingsError):
            s.parse(raw, "mm")

    def test_title_off_by_default(self):
        cfg, _ = s.parse(ui_raw("mm"), "mm")
        self.assertFalse(cfg["add_title"])


class TestViewNames(unittest.TestCase):
    def test_room_name(self):
        self.assertEqual(g.view_base_name("Room name", "", "Kitchen", "N"), "Kitchen - North")
        self.assertEqual(g.view_base_name("Room name", "x", "Kitchen", "SW"), "Kitchen - South-West")

    def test_prefix(self):
        self.assertEqual(g.view_base_name("Custom prefix", " Flat 2 ", "Kitchen", "E"), "Flat 2 - East")
        with self.assertRaises(g.GeometryError):
            g.view_base_name("Custom prefix", "", "Kitchen", "E")


if __name__ == "__main__":
    unittest.main()
