"""Restyles gallery3d.js in place, after saving a backup."""
import os, shutil, sys

os.chdir(os.path.dirname(os.path.abspath(__file__)))
name = "gallery3d.js"
js = open(name, encoding="utf-8").read()
if "g3forward" in js:
    sys.exit("Already updated. Nothing changed.")

def between(start, end, new):
    """Replace from start up to (not including) end."""
    global js
    if js.count(start) != 1 or js.count(end) != 1:
        sys.exit("Your gallery3d.js differs from what I expected. Nothing changed. Near: " + start)
    a, b = js.index(start), js.index(end)
    js = js[:a] + new + js[b:]

# near-black background, dark gray grid, gentler tilt
between("#g3{position:fixed", "#g3[open]{",
    "#g3{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;border:0;padding:0;background:#060606;color:#f4f7fb;overflow:clip}\n")
between("#g3 .stage{", "#g3 .floor{position",
    "#g3 .stage{position:absolute;inset:0;overflow:clip;perspective:1100px;touch-action:none;cursor:grab;background:#060606}\n")
between("#g3 .floor{position", "#g3 .floor::before",
    "#g3 .floor{position:absolute;left:50%;top:66%;width:0;height:0;transform-style:preserve-3d;transform:rotateX(42deg)}\n")
js = js.replace("#4fb3ff30", "#ffffff14").replace("background:#050a14f2", "background:#060606f5")
js = js.replace("rotateX(52deg) translateY", "rotateX(42deg) translateY")

# the selected group's videos come forward from where the group was
js = js.replace("@media(prefers-reduced-motion:reduce)",
    "#g3 .sheet.forward{animation:g3forward .55s cubic-bezier(.2,.7,.2,1) both}\n@keyframes g3forward{from{opacity:0;transform:scale(.45)}}\n@media(prefers-reduced-motion:reduce)")
between("function openGroup(g) {", "function play(item) {", """function openGroup(g, from) {
  const r = from && from.getBoundingClientRect();
  view.style.transformOrigin = r ? `${r.x + r.width / 2}px ${r.y + r.height / 2}px` : 'center';
  view.classList.toggle('forward', !!r);
  level = 'group'; group = g;
  const list = el('div', 'list'); list.append(...g.items.map(card));
  show(el('h2', '', g.name), list);
}

""")
js = js.replace("() => openGroup(g));", "() => openGroup(g, b));")
js = js.replace("function play(item) {\n", "function play(item) {\n  view.classList.remove('forward');\n")

# larger groups, closer together
between("function build() {", "function tick() {", """function build() {
  const narrow = innerWidth < 700;
  const w = narrow ? innerWidth * .76 : Math.min(380, innerWidth * .29);
  const cols = narrow ? [0] : [-(w + 28), 0, w + 28];
  const gap = Math.max(...groups.map(g => Math.min(g.items.length, 4))) > 2 ? w * 1.4 + 50 : w * .7 + 70;
  floor.replaceChildren(...groups.map((g, i) => {
    const b = button('group', '', () => openGroup(g, b));
    const col = i % cols.length, row = Math.floor(i / cols.length);
    const y = -row * gap - (col === 1 ? 60 : 0) - w * .55;
    b.style.cssText = `--w:${w}px;left:${cols[col]}px;top:${y}px`;
    b.setAttribute('aria-label', 'Open ' + g.name);
    b.append(...g.items.slice(0, 4).map(thumb), el('b', '', g.name));
    b.onfocus = () => { if (b.matches(':focus-visible')) move(row * gap); };
    return b;
  }));
  max = Math.max(0, Math.ceil(groups.length / cols.length) - 1) * gap + 120;
}

""")

js = js.replace("linear-gradient(160deg,#1c4a80,#0b1220)", "#161616")
shutil.copy(name, name + ".before-restyle")
open(name, "w", encoding="utf-8").write(js)
print("Updated. Backup saved as " + name + ".before-restyle")
