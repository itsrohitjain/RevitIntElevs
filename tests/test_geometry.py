# -*- coding: utf-8 -*-
"""CPython unit tests for cs_roomelev.geometry (no Revit needed).
Run:  python -m unittest discover -s tests -v   (from the project folder)
"""
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src", "IntElevs.extension", "lib"))

from cs_roomelev import geometry as g  # noqa: E402

CM = g.CM
M = 100 * CM


def segs(pts):
    return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]


def rot(pts, deg, about=(0.0, 0.0)):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    out = []
    for x, y in pts:
        x -= about[0]
        y -= about[1]
        out.append((about[0] + c * x - s * y, about[1] + s * x + c * y))
    return out


RECT = [(0, 0), (4 * M, 0), (4 * M, 3 * M), (0, 3 * M)]          # CCW 4 x 3 m


def run(pts, offset=5 * CM, far=30 * CM, suppress=True, mode="Revit order"):
    verts, info = g.clean_loop(segs(pts))
    sp = verts
    if suppress:
        sp, _ = g.suppress_pockets(verts, 100 * CM, 50 * CM)
    theta, _ = g.dominant_angle(sp)
    specs = g.build_specs(sp, verts, theta, offset, far)
    specs, _ = g.order_specs(specs, mode, info["first_segment_outward"])
    return specs, theta, info, sp


class TestClean(unittest.TestCase):
    def test_rectangle(self):
        v, info = g.clean_loop(segs(RECT))
        self.assertEqual(len(v), 4)
        self.assertFalse(info["input_was_cw"])

    def test_closed_loop_has_no_gap_warnings(self):
        v, info = g.clean_loop(segs(RECT))
        self.assertEqual(info["warnings"], [])

    def test_real_gap_is_reported(self):
        sg = segs(RECT)
        sg[1] = ((sg[1][0][0], sg[1][0][1] + 10 * CM), sg[1][1])
        v, info = g.clean_loop(sg)
        self.assertTrue(any("gap of 10.00 cm" in w for w in info["warnings"]), info["warnings"])

    def test_cw_input_is_reversed(self):
        v, info = g.clean_loop(segs(list(reversed(RECT))))
        self.assertTrue(info["input_was_cw"])
        self.assertGreater(g.signed_area(v), 0)

    def test_collinear_split_merged(self):
        pts = [(0, 0), (2 * M, 0), (4 * M, 0), (4 * M, 3 * M), (2 * M, 3 * M), (0, 3 * M)]
        v, _ = g.clean_loop(segs(pts))
        self.assertEqual(len(v), 4)

    def test_micro_segment_dropped(self):
        pts = [(0, 0), (4 * M, 0), (4 * M + 0.2 * CM, 0.2 * CM), (4 * M, 3 * M), (0, 3 * M)]
        v, info = g.clean_loop(segs(pts))
        self.assertEqual(len(v), 4)

    def test_degenerate(self):
        with self.assertRaises(g.GeometryError):
            g.clean_loop(segs([(0, 0), (1, 0), (2, 0)]))
        with self.assertRaises(g.GeometryError):
            g.clean_loop([])


class TestPockets(unittest.TestCase):
    def niche(self, w, d):
        # 4 x 3 m room, niche of width w, depth d in the north wall (outward = +Y)
        x0 = 1.5 * M
        return [(0, 0), (4 * M, 0), (4 * M, 3 * M), (x0 + w, 3 * M), (x0 + w, 3 * M + d),
                (x0, 3 * M + d), (x0, 3 * M), (0, 3 * M)]

    def test_small_niche_suppressed(self):
        v, _ = g.clean_loop(segs(self.niche(80 * CM, 40 * CM)))
        out, rep = g.suppress_pockets(v, 100 * CM, 50 * CM)
        self.assertEqual(len(out), 4)
        self.assertEqual(len(rep), 1)
        self.assertAlmostEqual(rep[0]["opening_cm"], 80, places=6)

    def test_wide_niche_kept(self):
        v, _ = g.clean_loop(segs(self.niche(120 * CM, 40 * CM)))
        out, rep = g.suppress_pockets(v, 100 * CM, 50 * CM)
        self.assertEqual(len(out), 8)

    def test_deep_niche_kept(self):
        v, _ = g.clean_loop(segs(self.niche(80 * CM, 60 * CM)))
        out, rep = g.suppress_pockets(v, 100 * CM, 50 * CM)
        self.assertEqual(len(out), 8)

    def test_protrusion_not_suppressed(self):
        # pilaster sticking INTO the room is not a niche
        v, _ = g.clean_loop(segs(self.niche(80 * CM, -30 * CM)))
        out, rep = g.suppress_pockets(v, 100 * CM, 50 * CM)
        self.assertEqual(len(out), 8)

    def test_niche_far_clip_uses_raw(self):
        specs, theta, info, sp = run(self.niche(80 * CM, 40 * CM))
        north = [s for s in specs if s["local"] == "+Y"][0]
        self.assertAlmostEqual(north["near_wall"], 3 * M, places=6)
        self.assertAlmostEqual(north["far_wall"], 3 * M + 40 * CM, places=6)


class TestFrameAndSpecs(unittest.TestCase):
    def assert_valid(self, specs):
        for s in specs:
            self.assertEqual(g.check_basis(*g.view_basis(s)), [], s["local"])

    def test_rectangle_specs(self):
        specs, theta, info, _ = run(RECT)
        self.assertAlmostEqual(theta, 0.0, places=6)
        self.assert_valid(specs)
        by = dict((s["local"], s) for s in specs)
        self.assertAlmostEqual(by["+Y"]["width"], 4 * M)
        self.assertAlmostEqual(by["+X"]["width"], 3 * M)
        self.assertAlmostEqual(by["+Y"]["cut_depth"], 3 * M - 5 * CM)
        self.assertAlmostEqual(by["+Y"]["clip_depth"], 35 * CM)
        # origin of the north view: centre of north wall, 5 cm inside
        self.assertAlmostEqual(by["+Y"]["origin2d"][0], 2 * M)
        self.assertAlmostEqual(by["+Y"]["origin2d"][1], 3 * M - 5 * CM)
        # looking north, right is east (not mirrored)
        self.assertAlmostEqual(by["+Y"]["right"][0], 1.0)
        self.assertAlmostEqual(by["+Y"]["right"][1], 0.0)
        self.assertEqual(by["+Y"]["compass"], "N")

    def test_clockwise_order_and_corner_continuity(self):
        specs, _, _, _ = run(RECT, mode="North-most")
        self.assertEqual([s["compass"] for s in specs], ["N", "E", "S", "W"])
        # right edge of each view == left edge of the next (shared room corner)
        for a, b in zip(specs, specs[1:] + specs[:1]):
            ra = g.dot(a["origin2d"], a["right"]) + a["width"] / 2   # right end along a.right
            lb = g.dot(b["origin2d"], b["right"]) - b["width"] / 2   # left end along b.right
            corner_a = g.add(g.mul(a["right"], ra), g.mul(a["look"], a["near_wall"]))
            corner_b = g.add(g.mul(b["right"], lb), g.mul(b["look"], b["near_wall"]))
            self.assertAlmostEqual(g.dist(corner_a, corner_b), 0.0, places=6)

    def test_center_and_rmid(self):
        pts = rot(RECT, 30.0, (10 * M, 5 * M))
        specs, _, _, _ = run(pts)
        cx = sum(p[0] for p in pts) / 4.0
        cy = sum(p[1] for p in pts) / 4.0
        for s in specs:
            self.assertAlmostEqual(s["center2d"][0], cx, places=6)
            self.assertAlmostEqual(s["center2d"][1], cy, places=6)
            # the room centre is in the middle of every view's width
            self.assertAlmostEqual(g.dot(s["center2d"], s["right"]), s["rmid"], places=6)

    def test_rotated_room(self):
        for deg in (17.0, 30.0, 44.0, -30.0, 60.0, 90.0, 135.0):
            pts = rot(RECT, deg, (10 * M, 5 * M))
            specs, theta, _, _ = run(pts)
            d = (theta - deg) % 90.0
            self.assertTrue(min(d, 90 - d) < 1e-6, (deg, theta))
            self.assert_valid(specs)
            widths = sorted(round(s["width"] / M, 6) for s in specs)
            self.assertEqual(widths, [3.0, 3.0, 4.0, 4.0])
            for s in specs:
                self.assertAlmostEqual(s["clip_depth"], 35 * CM, places=6)

    def test_cw_and_ccw_give_same_specs(self):
        a, _, _, _ = run(RECT, mode="North-most")
        b, _, _, _ = run(list(reversed(RECT)), mode="North-most")
        for x, y in zip(a, b):
            self.assertEqual(x["local"], y["local"])
            self.assertAlmostEqual(x["cut_depth"], y["cut_depth"])
            self.assertAlmostEqual(x["width"], y["width"])

    def test_l_shape(self):
        L = [(0, 0), (6 * M, 0), (6 * M, 2 * M), (3 * M, 2 * M), (3 * M, 5 * M), (0, 5 * M)]
        specs, theta, _, _ = run(L, mode="North-most")
        self.assert_valid(specs)
        north = specs[0]
        self.assertEqual(north["compass"], "N")
        self.assertAlmostEqual(north["near_wall"], 2 * M)   # nearest north-facing wall
        self.assertAlmostEqual(north["far_wall"], 5 * M)
        self.assertAlmostEqual(north["width"], 6 * M)

    def test_start_modes(self):
        rect = [(0, 0), (6 * M, 0), (6 * M, 3 * M), (0, 3 * M)]
        for mode, first in (("North-most", "N"), ("South-most", "S"),
                            ("East-most", "E"), ("West-most", "W")):
            specs, _, _, _ = run(rect, mode=mode)
            self.assertEqual(specs[0]["compass"], first, mode)
        specs, _, _, _ = run(rect, mode="Longest wall")
        self.assertIn(specs[0]["compass"], ("N", "S"))
        # Revit order: first segment (0,0)->(6,0) is the south wall
        specs, _, _, _ = run(rect, mode="Revit order")
        self.assertEqual(specs[0]["compass"], "S")
        # reversed list: first segment (0,3m)->(6m,3m) is the north wall
        specs, _, _, _ = run(list(reversed(rect)), mode="Revit order")
        self.assertEqual(specs[0]["compass"], "N")

    def test_revit_order_cw(self):
        cw = [(0, 3 * M), (4 * M, 3 * M), (4 * M, 0), (0, 0)]   # first seg = north wall, CW loop
        specs, _, info, _ = run(cw, mode="Revit order")
        self.assertTrue(info["input_was_cw"])
        self.assertEqual(specs[0]["compass"], "N")


class TestHeightsAndText(unittest.TestCase):
    def test_room_height_mode(self):
        z, y0, y1 = g.vertical_range("Room Height + Padding", 10.0, 0.5, 9.0, 20 * CM, 5 * CM)
        self.assertAlmostEqual(z, 10.5)
        self.assertAlmostEqual(y0, -5 * CM)
        self.assertAlmostEqual(y1, 9.0 + 20 * CM)

    def test_absolute_mode(self):
        z, y0, y1 = g.vertical_range("Absolute from level", 10.0, 0.5, 9.0, 300 * CM, 5 * CM)
        self.assertAlmostEqual(z + y0, 10.0 - 5 * CM)
        self.assertAlmostEqual(z + y1, 10.0 + 300 * CM)

    def test_bad_heights(self):
        with self.assertRaises(g.GeometryError):
            g.vertical_range("Room Height + Padding", 0, 0, 0, 0, 0)
        with self.assertRaises(g.GeometryError):
            g.vertical_range("Absolute from level", 0, 0, 9, -10 * CM, 5 * CM)

    def test_titles(self):
        self.assertEqual(g.title_text("Name", "KITCHEN", "101", "L1"), "KITCHEN")
        self.assertEqual(g.title_text("Name + Number", "KITCHEN", "101", "L1"), "KITCHEN - 101")
        self.assertEqual(g.title_text("Name + Level", "KITCHEN", "101", "L1"), "KITCHEN - L1")
        self.assertEqual(g.title_text("Name + Number + Level", "KITCHEN", "101", "L1"), "KITCHEN - 101 - L1")

    def test_unique_name(self):
        ex = set(["A", "A (2)"])
        self.assertEqual(g.unique_name("A", ex), "A (3)")
        self.assertEqual(g.unique_name("B", ex), "B")
        self.assertEqual(g.unique_name("B", ex), "B (2)")

    def test_mirrored_basis_detected(self):
        self.assertTrue(g.check_basis((1, 0, 0), (0, 0, 1), (0, 1, 0)))   # left-handed
        self.assertEqual(g.check_basis((1, 0, 0), (0, 0, 1), (0, -1, 0)), [])


if __name__ == "__main__":
    unittest.main()
