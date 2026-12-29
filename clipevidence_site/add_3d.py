"""Adds the 3D gallery to clipevidence_gallery.html, after saving a backup."""
import os, shutil, sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))
page = "clipevidence_gallery.html"
html = open(page, encoding="utf-8").read()
if "gallery3d.js" in html:
    sys.exit("Already added. Nothing changed.")
if not os.path.isfile("gallery3d.js"):
    sys.exit("gallery3d.js is not in this folder. Nothing changed.")
if html.count("</body>") != 1 or "function renderResults" not in html:
    sys.exit("Your page differs from what I expected. Nothing changed.")
shutil.copy(page, page + ".before-3d")
open(page, "w", encoding="utf-8").write(html.replace("</body>", '<script src="gallery3d.js"></script>\n</body>'))
print("Added. Backup saved as " + page + ".before-3d")
