# -*- coding: utf-8 -*-
"""The 'how it works' screen and the small settings file it uses."""
import io
import json
import os

from pyrevit import forms
from System.Windows.Markup import XamlReader

HERE = os.path.dirname(os.path.abspath(__file__))
XAML = os.path.join(HERE, "welcome.xaml")
ART = os.path.join(HERE, "welcome_art.xaml")


def settings_path():
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(root, "HandrailTools", "settings.json")


def load_settings():
    try:
        with io.open(settings_path(), "r", encoding="utf-8") as f:
            return json.loads(f.read())
    except Exception:
        return {}


def save_settings(s):
    p = settings_path()
    try:
        if not os.path.isdir(os.path.dirname(p)):
            os.makedirs(os.path.dirname(p))
        with io.open(p, "w", encoding="utf-8") as f:
            f.write(u"" + json.dumps(s))
    except Exception:
        pass


class WelcomeWindow(forms.WPFWindow):
    def __init__(self):
        forms.WPFWindow.__init__(self, XAML)
        try:
            with io.open(ART, "r", encoding="utf-8") as f:
                self.ArtBox.Child = XamlReader.Parse(f.read())
        except Exception as ex:
            print(u"Welcome drawing not loaded: {}".format(ex))
        self.HideBox.IsChecked = bool(load_settings().get("hide_welcome"))

    def start_click(self, sender, args):
        s = load_settings()
        s["hide_welcome"] = bool(self.HideBox.IsChecked)
        save_settings(s)
        self.Close()


def show(force=False):
    """Show the screen unless the user turned it off (force: always)."""
    if force or not load_settings().get("hide_welcome"):
        WelcomeWindow().ShowDialog()
