"""Adds the heading and per-video selection to gallery3d.js, after a backup."""
import os, shutil, sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))
name = "gallery3d.js"
js = open(name, encoding="utf-8").read()
if "g3-head" in js:
    sys.exit("Already refined. Nothing changed.")

def swap(old, new):
    global js
    if js.count(old) != 1:
        sys.exit("Your gallery3d.js differs from what I expected. Nothing changed. Missing: " + old)
    js = js.replace(old, new)

swap("@media(prefers-reduced-motion:reduce){", """#g3 .g3-head{position:absolute;z-index:1;top:18px;left:0;right:0;text-align:center;pointer-events:none;text-shadow:0 2px 8px #000}
#g3 .g3-head h2{font-weight:500;font-size:22px}
#g3 .g3-head p{color:#b5b5b5;font-size:14px}
#g3 .group{transform-style:preserve-3d;cursor:default}
#g3 .group:hover,#g3 .group:focus-visible{transform:none;outline:0}
#g3 .vid{position:relative;padding:0;border:0;background:none;color:#fff;cursor:pointer;transition:transform .3s ease}
#g3 .vid .thumb{width:100%}
#g3 .vid>span:last-child{position:absolute;left:0;right:0;bottom:0;padding:24px 8px 8px;background:linear-gradient(transparent,#000e);font:500 15px Manrope,sans-serif;opacity:0;transition:opacity .3s}
#g3 .vid:hover,#g3 .vid:focus-visible{transform:translateZ(45px);outline:2px solid #C7F36B}
#g3 .vid:hover>span:last-child,#g3 .vid:focus-visible>span:last-child{opacity:1}
#g3 .picked{outline:2px solid #C7F36B}
#g3 .card:hover,#g3 .card:focus-visible{outline:2px solid #C7F36B;outline-offset:4px}
#g3 .name{position:absolute;left:0;top:100%;margin-top:10px;border:1px solid #555;background:#111;color:#ddd;padding:3px 14px;border-radius:99px;cursor:pointer}
#g3 .analyse{background:#C7F36B;color:#070c14}
@media(max-width:700px){#g3 .g3-head{top:0;padding:72px 12px 22px;background:linear-gradient(#060606 80%,transparent)}}
@media(hover:none){#g3 .vid>span:last-child{opacity:1}}
@media(prefers-reduced-motion:reduce){#g3 .vid:hover,#g3 .vid:focus-visible,#g3 .card:hover,#g3 .card:focus-visible{transform:none}""")

swap("stage.append(floor);", """const head = el('div', 'g3-head');
head.append(el('h2', '', 'Explore health claims'), el('p', '', 'Select a video to watch it and view its analysis.'));
dlg.append(head);
let picked = null, from3d = false;
stage.append(floor);""")

swap("const card = item => { const c = button('card', '', () => play(item));",
     "const card = item => { const c = button(item === picked ? 'card picked' : 'card', '', () => play(item));")

# each video in the 3D view becomes its own button; the group label still opens the group
swap("const b = button('group', '', () => openGroup(g, b));", "const b = el('div', 'group');")
swap("b.setAttribute('aria-label', 'Open ' + g.name);\n", "")
swap("b.append(...g.items.slice(0, 4).map(thumb), el('b', '', g.name));", """const videos = g.items.slice(0, 4).map(item => {
      const v = button('vid', '', () => {
        floor.querySelectorAll('.picked').forEach(x => x.classList.remove('picked'));
        v.classList.add('picked');
        play(item, true); group = g;
      });
      v.append(thumb(item), el('span', '', item.title));
      return v;
    });
    const label = button('name', g.name + (g.items.length > 4 ? ' (see all)' : ''), () => openGroup(g, b));
    b.append(...videos, label);""")
swap("b.onfocus = () => { if (b.matches(':focus-visible')) move(row * gap); };",
     "b.addEventListener('focusin', e => { if (e.target.matches(':focus-visible')) move(row * gap); });")

swap("function play(item) {\n", "function play(item, direct) {\n  picked = item; from3d = !!direct;\n")
swap("const analyse = button('btn', 'View analysis'", "const analyse = button('btn analyse', 'View analysis'")
swap("if (level === 'video' && !simple) openGroup(group);",
     "if (level === 'video' && !simple && from3d) { home(); floor.querySelector('.picked')?.focus({ preventScroll: true }); }\n  else if (level === 'video' && !simple) openGroup(group);")
swap("level = 'home'; stop(); view.hidden = true;", "level = 'home'; stop(); view.hidden = true; head.hidden = false;")
swap("stop(); view.append(inner);", "stop(); head.hidden = true; view.append(inner);")

shutil.copy(name, name + ".before-refine")
open(name, "w", encoding="utf-8").write(js)
print("Updated. Backup saved as " + name + ".before-refine")
