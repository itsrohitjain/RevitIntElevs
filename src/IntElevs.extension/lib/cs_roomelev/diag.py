# -*- coding: utf-8 -*-
"""Diagnostic log: %USERPROFILE%\\Desktop\\RoomElevations_Diagnostic.txt

Every write opens, appends and closes the file, so the log survives a Revit
crash. Each run starts with a RUN START banner.
"""
import io
import os
import sys
import datetime
import traceback

LOG_NAME = "RoomElevations_Diagnostic.txt"


def log_path():
    home = os.environ.get("USERPROFILE") or os.path.expanduser("~")
    desk = os.path.join(home, "Desktop")
    if not os.path.isdir(desk):
        desk = home
    return os.path.join(desk, LOG_NAME)


def _text(s):
    try:
        return unicode(s)  # noqa: F821  (IronPython 2.7)
    except NameError:
        return str(s)
    except UnicodeDecodeError:
        return str(s).decode("utf-8", "replace")


class DiagLog(object):
    def __init__(self, path=None):
        self.path = path or log_path()
        self.errors = 0
        self.warnings = 0

    def _write(self, level, msg):
        stamp = datetime.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = u"%s [%s] %s\n" % (stamp, level, _text(msg))
        with io.open(self.path, "a", encoding="utf-8") as f:
            f.write(line)

    def info(self, msg):
        self._write("INFO", msg)

    def warn(self, msg):
        self.warnings += 1
        self._write("WARN", msg)

    def error(self, msg):
        self.errors += 1
        self._write("ERROR", msg)

    def exc(self, context):
        """Log the current exception with its full traceback."""
        self.errors += 1
        self._write("ERROR", u"%s\n%s" % (_text(context), _text(traceback.format_exc())))

    def before(self, call, **kw):
        self._write("CALL", u"BEFORE %s %s" % (call, _fmt(kw)))

    def after(self, call, **kw):
        self._write("CALL", u"AFTER  %s %s" % (call, _fmt(kw)))

    def banner(self, title):
        with io.open(self.path, "a", encoding="utf-8") as f:
            f.write(u"\n" + u"=" * 78 + u"\n")
            f.write(u"%s  %s\n" % (_text(title), datetime.datetime.now().isoformat()))
            f.write(u"=" * 78 + u"\n")

    def environment(self, app, tool_version):
        self.info("Tool version: %s" % tool_version)
        try:
            self.info("Revit: %s | build %s | subversion %s | language %s" % (
                app.VersionName, app.VersionBuild,
                getattr(app, "SubVersionNumber", "?"), app.Language))
        except Exception:
            self.exc("could not read Revit version")
        self.info("Python engine: %s" % sys.version.replace("\n", " "))
        self.info("Platform: %s" % sys.platform)
        try:
            from pyrevit import versionmgr
            self.info("pyRevit: %s" % versionmgr.get_pyrevit_version().get_formatted())
        except Exception:
            self.exc("could not read pyRevit version")


def _fmt(kw):
    if not kw:
        return u""
    return u" ".join(u"%s=%s" % (k, _text(v)) for k, v in sorted(kw.items()))


def fmt_pt(p):
    if p is None:
        return "None"
    if len(p) == 2:
        return "(%.4f, %.4f)" % (p[0], p[1])
    return "(%.4f, %.4f, %.4f)" % (p[0], p[1], p[2])


def fmt_xyz(v):
    if v is None:
        return "None"
    return "(%.4f, %.4f, %.4f)" % (v.X, v.Y, v.Z)
