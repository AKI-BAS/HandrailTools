# -*- coding: utf-8 -*-
"""The HR_ parameters on HandrailTools pieces (Generic Models).

Pure Python. GUIDs are fixed so schedules, tags and filters made in one
project work in the next.  (name, kind, guid, description)
"""
ALL = [
    ("HR_Railing", "text", "4f2e402d-3232-4153-ab92-cf66d7988ebd",
     "Railing id: every piece of one railing shares it."),
    ("HR_Design", "text", "97f0bf26-69cd-42db-9c81-6af1951c2b10",
     "Design name (from the designer)."),
    ("HR_Part", "text", "6ee2f57f-8e0d-4fe7-958c-2a3f5d3c5f05",
     "Top rail, Baluster, Post, Post plate, Wall bracket..."),
    ("HR_Section", "text", "eefa8de4-c98e-4a40-aaa4-6e6d6c011d87",
     u"Section or plate size, e.g. Ø42×2.5 or 100×160 R8 t8."),
    ("HR_Finish", "text", "80bb0d55-1d8d-4d09-8851-5a8ad73cd73a",
     "Finish, e.g. RAL 6000 Patina green."),
    ("HR_Material", "material", "f46ececc-ebf7-40af-bd39-a5c50f428a40",
     "Material of the piece (made by HandrailTools from material + finish)."),
    ("HR_Length", "length", "3ffa2d47-c63f-40ce-b46e-b07065899ca0",
     "Cut length (centreline, bends included). Plates and brackets: 0."),
    ("HR_Bolts", "number", "c423f034-4b99-4905-a24a-4bc3d607f72a",
     "Number of bolts on this piece."),
    ("HR_BoltType", "text", "6c9e23a7-a5a4-4d13-b4ab-577425ccd67f",
     "Bolt size and head, e.g. M8 hex."),
    ("HR_Weight", "number", "bbbc2088-14fd-47fe-b2e5-1e9a4b376f50",
     "Weight in kg (calculated)."),
    ("HR_Mark", "text", "54629614-a273-4f68-b3d5-e7e8d33f5cdc",
     "Piece mark: identical pieces share it across the project (TR01, BA02...)."),
]
KINDS = dict((n, k) for n, k, _, _ in ALL)
NAMES = [n for n, _, _, _ in ALL]

# mark prefixes per part
PREFIX = {
    u"Top rail": u"TR", u"Bottom rail": u"BR", u"Infill bar": u"IB", u"Baluster": u"BA",
    u"Post": u"PO", u"Post plate": u"PP", u"Wall bracket": u"WB",
}
