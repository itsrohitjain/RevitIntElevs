# -*- coding: utf-8 -*-
"""Settings: defaults, parsing/validation and pyRevit config persistence.

All distances are stored in millimetres. The dialog shows them in the
project's display unit: mm for metric files, inches for imperial files.
"""
from cs_roomelev import geometry

CONFIG_SECTION = "CollabStudioRoomElevations"

MM_PER_FT = 304.8
UNIT_FACTORS_MM = {"mm": 1.0, "in": 25.4}   # display unit -> mm

# distance settings (stored in mm): key -> (label, min_mm, max_mm)
DISTANCES = [
    ("offset_mm", "Offset from wall", 0, 5000),
    ("far_clip_mm", "Far clip", 0, 50000),
    ("top_mm", "Top", -1000000, 1000000),
    ("bottom_mm", "Bottom", -1000000, 1000000),
    ("pocket_width_mm", "Pocket max width", 0, 100000),
    ("pocket_depth_mm", "Pocket max depth", 0, 100000),
    ("title_gap_mm", "Title gap", 0, 10000),
    ("room_gap_mm", "Room gap", 0, 10000),
    ("view_gap_mm", "Gap between views", 0, 10000),
]
DIST_KEYS = [d[0] for d in DISTANCES]

DEFAULTS = {
    "room_source": "Active document",       # or "Linked model"
    "room_mode": "Pick rooms after Create",  # or "Use selected rooms"
    "view_kind": "Interior elevation",       # or "Section"
    "sheet": "",                            # "<number> - <name>"
    "offset_mm": "0",
    "far_clip_mm": "300",
    "scale": "50",
    "section_type": "",
    "elevation_type": "",
    "view_template": "<None>",
    "height_mode": "Room Height + Padding",
    "top_mm": "0",
    "bottom_mm": "0",
    "start_wall": "Revit order",
    "suppress_pockets": True,
    "pocket_width_mm": "1000",
    "pocket_depth_mm": "500",
    "name_source": "Room name",             # or "Custom prefix"
    "name_prefix": "",
    "add_room_title": False,
    "title_pattern": "Name + Number",
    "text_type": "2.5mm Arial",
    "title_position": "Below",
    "title_align": "Left",
    "title_gap_mm": "10",
    "room_gap_mm": "50",
    "view_gap_mm": "10",
    "add_outline": False,
    "outline_weight": "8",
}

ROOM_SOURCES = ["Active document", "Linked model"]
ROOM_MODES = ["Use selected rooms", "Pick rooms after Create"]
VIEW_KINDS = ["Interior elevation", "Section"]
TITLE_POSITIONS = ["Above", "Below"]
TITLE_ALIGNS = ["Left", "Center", "Right"]
SCALES = ["20", "25", "50", "100"]


class SettingsError(Exception):
    pass


def _float(raw, label):
    s = (u"%s" % raw).strip().replace(",", ".")
    try:
        return float(s)
    except ValueError:
        raise SettingsError("%s: '%s' is not a number" % (label, raw))


def _choice(v, options, label):
    if v not in options:
        raise SettingsError("%s: '%s' is not one of %s" % (label, v, ", ".join(options)))
    return v


def fmt_num(v):
    """Compact number text: 50, 1.97, 0.5."""
    t = "%.3f" % v
    t = t.rstrip("0").rstrip(".")
    return "0" if t in ("-0", "") else t


def mm_to_display(mm_text, unit):
    return fmt_num(_float(mm_text, "value") / UNIT_FACTORS_MM[unit])


def display_to_mm(text, unit, label):
    return _float(text, label) * UNIT_FACTORS_MM[unit]


def parse(raw, unit):
    """raw: UI values (distances in `unit`) -> (validated cfg in feet, raw_mm to save)."""
    if unit not in UNIT_FACTORS_MM:
        raise SettingsError("unknown display unit %r" % unit)
    out = {}
    raw_mm = dict(raw)
    for key, label, lo, hi in DISTANCES:
        mm = display_to_mm(raw[key], unit, "%s (%s)" % (label, unit))
        if mm < lo or mm > hi:
            raise SettingsError("%s must be between %s and %s %s" % (
                label, fmt_num(lo / UNIT_FACTORS_MM[unit]), fmt_num(hi / UNIT_FACTORS_MM[unit]), unit))
        raw_mm[key] = fmt_num(mm)
        out[key[:-3]] = mm / MM_PER_FT        # e.g. "offset" in feet
    out["room_source"] = _choice(raw["room_source"], ROOM_SOURCES, "Room source")
    out["room_mode"] = _choice(raw["room_mode"], ROOM_MODES, "Rooms")
    out["view_kind"] = _choice(raw["view_kind"], VIEW_KINDS, "View kind")
    scale = _float(raw["scale"], "Scale 1:")
    if scale < 1 or scale > 5000 or scale != int(scale):
        raise SettingsError("Scale must be a whole number from 1 to 5000")
    out["scale"] = int(scale)
    out["height_mode"] = _choice(raw["height_mode"], geometry.HEIGHT_MODES, "Height mode")
    if out["height_mode"] == "Absolute from level" and out["top"] + out["bottom"] <= 0:
        raise SettingsError("Absolute mode: top above level plus bottom below level must be > 0")
    out["start_wall"] = _choice(raw["start_wall"], geometry.START_MODES, "Starting wall")
    out["suppress_pockets"] = bool(raw["suppress_pockets"])
    out["name_source"] = _choice(raw["name_source"], geometry.NAME_SOURCES, "View name")
    out["name_prefix"] = (raw["name_prefix"] or u"").strip()
    if out["name_source"] == "Custom prefix" and not out["name_prefix"]:
        raise SettingsError("Type a prefix for the view names, or choose 'Room name'")
    bad = [c for c in u'\\:{}[]|;<>?`~' if c in out["name_prefix"]]
    if bad:
        raise SettingsError("The prefix contains characters Revit does not allow in view names: %s" % " ".join(bad))
    out["add_title"] = bool(raw["add_room_title"])
    out["title_pattern"] = _choice(raw["title_pattern"], geometry.TITLE_PATTERNS, "Title pattern")
    out["title_position"] = _choice(raw["title_position"], TITLE_POSITIONS, "Title position")
    out["title_align"] = _choice(raw["title_align"], TITLE_ALIGNS, "Title alignment")
    out["add_outline"] = bool(raw["add_outline"])
    w = _float(raw["outline_weight"], "Outline line weight")
    if w < 1 or w > 16 or w != int(w):
        raise SettingsError("Outline line weight must be a whole number 1-16")
    out["outline_weight"] = int(w)
    for k in ("sheet", "section_type", "elevation_type", "view_template", "text_type"):
        out[k] = raw[k]
    return out, raw_mm


def load():
    """Saved settings merged over DEFAULTS (pyRevit config)."""
    from pyrevit import script
    cfg = script.get_config(CONFIG_SECTION)
    data = dict(DEFAULTS)
    for k, default in DEFAULTS.items():
        if cfg.has_option(k):
            v = cfg.get_option(k, default)
            if isinstance(default, bool):
                v = v in (True, "True", "true", "1", 1)
            data[k] = v
    return data


def save(data):
    from pyrevit import script
    cfg = script.get_config(CONFIG_SECTION)
    for k in DEFAULTS:
        if k in data:
            cfg.set_option(k, data[k])
    script.save_config()
