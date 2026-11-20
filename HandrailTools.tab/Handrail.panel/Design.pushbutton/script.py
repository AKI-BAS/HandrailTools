# -*- coding: utf-8 -*-
"""Open the designer: draw profiles, plates and bolt heads, save designs to
the library. 'Place in Revit' goes straight on to placing it."""
__title__ = "Design"
__doc__ = "Design a railing: profiles, infill, posts, plates, bolts, finishes."

from pyrevit import script

from handrail.designer import open_designer
from handrail import placing

result = open_designer(mode="design")
if result:
    placing.place(result)
else:
    script.exit()
