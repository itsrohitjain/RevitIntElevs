# -*- coding: utf-8 -*-
"""WPF settings dialog. Handlers only read/validate UI values: no Revit API
calls happen here. All document data is passed in already collected; room
picking happens after the dialog has closed."""
from pyrevit import forms

from cs_roomelev import geometry, settings


def _fill(combo, items, selected=None, fallback_index=0):
    combo.Items.Clear()
    for it in items:
        combo.Items.Add(it)
    if selected is not None and selected in items:
        combo.SelectedItem = selected
    elif items:
        combo.SelectedIndex = min(fallback_index, len(items) - 1)


def _sel(combo):
    v = combo.SelectedItem
    return u"" if v is None else u"%s" % v


def _pick_default(names, saved, keywords):
    if saved in names:
        return saved
    for kw in keywords:
        for n in names:
            if kw in n.lower():
                return n
    return None


class ElevationWindow(forms.WPFWindow):
    def __init__(self, xaml_path, data, saved, n_active, n_linked, log_path, version, unit="mm"):
        self._ready = False
        self.unit = unit
        forms.WPFWindow.__init__(self, xaml_path)
        self.result = None
        self.data = data
        self.saved = saved
        self.n_active = n_active
        self.n_linked = n_linked
        self._chosen_type = {"Section": saved["section_type"],
                             "Interior elevation": saved["elevation_type"]}
        self.SubTitle.Text = u"Collab Studio  |  version %s" % version
        self.LogPathText.Text = u"Diagnostic log: %s" % log_path

        _fill(self.ViewKindCombo, settings.VIEW_KINDS, saved["view_kind"])
        sheets = sorted(data["sheets"].keys())
        _fill(self.SheetCombo, sheets, saved["sheet"])
        _fill(self.ScaleCombo, settings.SCALES, None)
        self.ScaleCombo.Text = saved["scale"]

        u = unit
        def d(k):
            try:
                return settings.mm_to_display(saved[k], u)
            except settings.SettingsError:       # bad saved value -> default
                return settings.mm_to_display(settings.DEFAULTS[k], u)
        self.OffsetLabel.Text = u"Offset from wall (%s)" % u
        self.FarClipLabel.Text = u"Far clip (%s)" % u
        self.PocketWidthLabel.Text = u"max width (%s)" % u
        self.PocketDepthLabel.Text = u"depth (%s)" % u
        self.ViewGapLabel.Text = u"Gap between views (%s)" % u
        self.RoomGapLabel.Text = u"Gap between rooms (%s)" % u
        self.TitleGapLabel.Text = u"Title gap (%s)" % u
        self.OffsetBox.Text = d("offset_mm")
        self.FarClipBox.Text = d("far_clip_mm")
        _fill(self.HeightModeCombo, geometry.HEIGHT_MODES, saved["height_mode"])
        self.TopBox.Text = d("top_mm")
        self.BottomBox.Text = d("bottom_mm")
        _fill(self.StartWallCombo, geometry.START_MODES, saved["start_wall"])
        self.PocketCheck.IsChecked = bool(saved["suppress_pockets"])
        self.PocketWidthBox.Text = d("pocket_width_mm")
        self.PocketDepthBox.Text = d("pocket_depth_mm")

        _fill(self.NameSourceCombo, geometry.NAME_SOURCES, saved["name_source"])
        self.PrefixBox.Text = saved["name_prefix"]
        self.TitleCheck.IsChecked = bool(saved["add_room_title"])
        _fill(self.PatternCombo, geometry.TITLE_PATTERNS, saved["title_pattern"])
        ttypes = sorted(data["text_types"].keys())
        default_tt = saved["text_type"] if saved["text_type"] in ttypes else (
            "2.5mm Arial" if "2.5mm Arial" in ttypes else None)
        _fill(self.TextTypeCombo, ttypes, default_tt)
        _fill(self.PositionCombo, settings.TITLE_POSITIONS, saved["title_position"])
        _fill(self.AlignCombo, settings.TITLE_ALIGNS, saved["title_align"])
        self.TitleGapBox.Text = d("title_gap_mm")
        self.RoomGapBox.Text = d("room_gap_mm")
        self.ViewGapBox.Text = d("view_gap_mm")
        self.OutlineCheck.IsChecked = bool(saved["add_outline"])
        self.OutlineWeightBox.Text = saved["outline_weight"]

        self._ready = True
        if saved["room_source"] == "Linked model" or (n_active == 0 and n_linked > 0):
            self.SrcLinked.IsChecked = True
        else:
            self.SrcActive.IsChecked = True
        n_sel = n_linked if self.SrcLinked.IsChecked else n_active
        if n_sel and saved["room_mode"] == "Use selected rooms":
            self.ModeSelected.IsChecked = True
        elif n_sel:
            self.ModeSelected.IsChecked = True   # rooms were selected: use them
        else:
            self.ModePick.IsChecked = True
        self._update_view_kind()
        self._update_rooms()
        self._update_height_labels()
        self._update_names()
        self._update_title()

    # ------------------------------------------------------------ handlers
    def name_changed(self, sender, args):
        if self._ready:
            self._update_names()

    def title_changed(self, sender, args):
        if self._ready:
            self._update_title()

    def source_changed(self, sender, args):
        if self._ready:
            self._update_rooms()

    def view_kind_changed(self, sender, args):
        if self._ready:
            self._update_view_kind()

    def height_mode_changed(self, sender, args):
        if self._ready:
            self._update_height_labels()

    def cancel_clicked(self, sender, args):
        self.result = None
        self.Close()

    def run_clicked(self, sender, args):
        raw = self._raw()
        problems = []
        if not raw["sheet"]:
            problems.append("Choose a target sheet.")
        kind_type = raw["elevation_type"] if raw["view_kind"] == "Interior elevation" else raw["section_type"]
        if not kind_type:
            problems.append("The project has no %s view type." % raw["view_kind"].lower())
        if raw["add_room_title"] and not raw["text_type"]:
            problems.append("Choose a text type for the title (or untick the title).")
        if raw["room_mode"] == "Use selected rooms" and not self._n_selected():
            problems.append("No rooms are selected: choose 'Pick rooms after Create'.")
        try:
            parsed, raw_mm = settings.parse(raw, self.unit)
        except settings.SettingsError as e:
            problems.append(u"%s" % e)
            parsed = raw_mm = None
        if problems:
            self.StatusText.Text = u" ".join(problems)
            return
        self.result = {"raw": raw_mm, "cfg": parsed}
        self.Close()

    # ------------------------------------------------------------ helpers
    def _kind(self):
        return _sel(self.ViewKindCombo) or "Interior elevation"

    def _source(self):
        return "Linked model" if self.SrcLinked.IsChecked else "Active document"

    def _mode(self):
        return "Use selected rooms" if self.ModeSelected.IsChecked else "Pick rooms after Create"

    def _n_selected(self):
        return self.n_linked if self._source() == "Linked model" else self.n_active

    def _update_view_kind(self):
        # remember the type chosen for the other kind before switching lists
        prev = getattr(self, "_shown_kind", None)
        if prev:
            self._chosen_type[prev] = _sel(self.SectionTypeCombo)
        kind = self._kind()
        names = sorted(self.data["view_types"][kind].keys())
        keywords = ["interior"] if kind == "Interior elevation" else ["section", "building"]
        _fill(self.SectionTypeCombo, names, _pick_default(names, self._chosen_type[kind], keywords))
        tnames = ["<None>"] + sorted(k for k in self.data["templates"][kind].keys() if k != "<None>")
        _fill(self.TemplateCombo, tnames, self.saved["view_template"])
        self.ViewTypeLabel.Text = u"Elevation type" if kind == "Interior elevation" else u"Section type"
        self._shown_kind = kind

    def _update_rooms(self):
        n = self._n_selected()
        where = u"linked model" if self._source() == "Linked model" else u"active document"
        self.ModeSelected.Content = u"Use selected rooms (%d)" % n
        self.ModeSelected.IsEnabled = bool(n)
        if not n:
            self.ModePick.IsChecked = True
        if self._mode() == "Use selected rooms":
            self.RoomCount.Text = u"%d room(s) selected in the %s" % (n, where)
            self.RoomHint.Text = u""
        else:
            self.RoomCount.Text = u"You will pick rooms in the %s after clicking Create." % where
            self.RoomHint.Text = (u"Click a room in the current plan view. After each room a small window asks: "
                                  u"'Pick another room' or 'Done - create elevations'.")

    def _update_names(self):
        custom = _sel(self.NameSourceCombo) == "Custom prefix"
        self.PrefixBox.IsEnabled = custom
        base = (self.PrefixBox.Text or u"").strip() if custom else u"<Room name>"
        if custom and not base:
            self.NamePreview.Text = u"Type a prefix, e.g. 'Kitchen' gives 'Kitchen - North'."
        else:
            self.NamePreview.Text = u"Views will be named:  %s - North,  %s - East,  ...  (direction of view)" % (base, base)

    def _update_title(self):
        self.TitleGrid.IsEnabled = bool(self.TitleCheck.IsChecked)

    def _update_height_labels(self):
        u = self.unit
        if _sel(self.HeightModeCombo) == "Absolute from level":
            self.TopLabel.Text = u"Top above level (%s)" % u
            self.BottomLabel.Text = u"Bottom below level (%s)" % u
            self.HeightHint.Text = u"Crop runs from (level - bottom) to (level + top), measured from the room's level."
        else:
            self.TopLabel.Text = u"Top padding (%s)" % u
            self.BottomLabel.Text = u"Bottom padding (%s)" % u
            self.HeightHint.Text = u"Crop runs from room base - bottom to room base + room height + top."

    def _raw(self):
        kind = self._kind()
        chosen = dict(self._chosen_type)
        chosen[kind] = _sel(self.SectionTypeCombo)
        return {
            "room_source": self._source(),
            "room_mode": self._mode(),
            "view_kind": kind,
            "sheet": _sel(self.SheetCombo),
            "offset_mm": self.OffsetBox.Text,
            "far_clip_mm": self.FarClipBox.Text,
            "scale": self.ScaleCombo.Text,
            "section_type": chosen["Section"],
            "elevation_type": chosen["Interior elevation"],
            "view_template": _sel(self.TemplateCombo) or "<None>",
            "height_mode": _sel(self.HeightModeCombo),
            "top_mm": self.TopBox.Text,
            "bottom_mm": self.BottomBox.Text,
            "start_wall": _sel(self.StartWallCombo),
            "suppress_pockets": bool(self.PocketCheck.IsChecked),
            "pocket_width_mm": self.PocketWidthBox.Text,
            "pocket_depth_mm": self.PocketDepthBox.Text,
            "name_source": _sel(self.NameSourceCombo),
            "name_prefix": self.PrefixBox.Text or u"",
            "add_room_title": bool(self.TitleCheck.IsChecked),
            "title_pattern": _sel(self.PatternCombo),
            "text_type": _sel(self.TextTypeCombo),
            "title_position": _sel(self.PositionCombo),
            "title_align": _sel(self.AlignCombo),
            "title_gap_mm": self.TitleGapBox.Text,
            "room_gap_mm": self.RoomGapBox.Text,
            "view_gap_mm": self.ViewGapBox.Text,
            "add_outline": bool(self.OutlineCheck.IsChecked),
            "outline_weight": self.OutlineWeightBox.Text,
        }
