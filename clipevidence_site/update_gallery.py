"""Edits clipevidence_gallery.html in place, after saving a backup."""
import os, shutil, sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))
page = "clipevidence_gallery.html"
html = open(page, encoding="utf-8").read()
if "function showThumb" in html:
    sys.exit("Already updated. Nothing changed.")

def swap(old, new):
    global html
    if html.count(old) != 1:
        sys.exit("Your page differs from what I expected. Nothing changed. Missing: " + old)
    html = html.replace(old, new)

swap("</style>", """.tile img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.tile em{position:absolute;left:16px;right:16px;top:42%;text-align:center;font-style:normal}
</style>""")
swap('id="back" type="button">Back to gallery<', 'id="back" type="button">Close video<')

start = "    const thumb = document.createElement('video');"
end = "    tile.onclick = () => openClip(item);"
if html.count(start) != 1 or html.count(end) != 1:
    sys.exit("Your gallery code differs from what I expected. Nothing changed.")
a, b = html.index(start), html.index(end)
html = html[:a] + "    tile.append(make('i', ''), make('span', item.title));\n    showThumb(tile, item);\n" + html[b:]

swap("function openClip(item) {", """function showThumb(tile, item) {
  const frame = () => {
    const v = document.createElement('video');
    v.muted = true; v.playsInline = true; v.preload = 'metadata';
    v.onerror = () => { v.remove(); tile.append(make('em', 'Video missing or unsupported')); };
    v.src = item.video + '#t=0.5';
    tile.prepend(v);
  };
  if (!item.thumbnail) return frame();
  const img = document.createElement('img');
  img.alt = '';
  img.onerror = () => { img.remove(); frame(); };
  img.src = item.thumbnail;
  tile.prepend(img);
}

function openClip(item) {""")
swap("v.src = item.video;\n", "v.poster = item.thumbnail || '';\n  v.src = item.video;\n")
swap("'No video added yet. Put a file at ' + item.video", "'This video is missing or cannot play in this browser: ' + item.video")
swap("  $('pvideo').pause();\n", "  const v = $('pvideo');\n  v.pause(); v.onerror = null; v.removeAttribute('src'); v.load();\n")
swap("$('view').onclick = () => {", "document.addEventListener('keydown', e => { if (e.key === 'Escape' && current) $('back').click(); });\n\n$('view').onclick = () => {")

shutil.copy(page, page + ".backup")
open(page, "w", encoding="utf-8").write(html)
print("Updated. Backup saved as " + page + ".backup")
