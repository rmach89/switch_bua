#!/usr/bin/env python3
"""Edit an EmulationStation gamelist.xml (stdlib only; replaces xmlstarlet).

  gamelist.py add    <gamelist> path=./x.sh name="X" desc=... image=... wheel=... thumbnail=...
  gamelist.py remove <gamelist> <path> [<path>...]

`add` replaces any existing entry with the same path.
"""
import os
import sys
import xml.etree.ElementTree as ET

ORDER = ["path", "name", "desc", "developer", "publisher", "genre",
         "image", "wheel", "thumbnail"]


def load(path):
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        try:
            return ET.parse(path)
        except ET.ParseError:
            os.replace(path, path + ".broken")   # keep the user's file, start clean
    return ET.ElementTree(ET.Element("gameList"))


def save(tree, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    ET.indent(tree, space="  ")
    tmp = path + ".tmp"
    tree.write(tmp, encoding="utf-8", xml_declaration=True)
    os.replace(tmp, path)


def drop(root, paths):
    for g in list(root.findall("game")):
        if (g.findtext("path") or "") in paths:
            root.remove(g)


def main(a):
    if len(a) < 4 or a[1] not in ("add", "remove"):
        print(__doc__, file=sys.stderr)
        return 2
    tree = load(a[2])
    root = tree.getroot()
    if a[1] == "remove":
        drop(root, set(a[3:]))
    else:
        fields = dict(x.split("=", 1) for x in a[3:])
        drop(root, {fields["path"]})
        g = ET.SubElement(root, "game")
        for k in ORDER + [k for k in fields if k not in ORDER]:
            if fields.get(k):
                ET.SubElement(g, k).text = fields[k]
    save(tree, a[2])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
