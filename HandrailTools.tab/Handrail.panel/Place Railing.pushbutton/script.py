# -*- coding: utf-8 -*-
"""Pick a stair, a Revit railing or model lines, pick a design, build it.

Select the stair / railing / lines first, or pick them after clicking."""
__title__ = "Place\nRailing"
__doc__ = ("Build a designed railing on a stair, along a Revit railing, or along "
           "model lines. Select them first or pick after clicking.")

from handrail import placing

placing.place(None)
