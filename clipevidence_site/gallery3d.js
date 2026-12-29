/* ClipEvidence 3D gallery. Reads gallery.json, never changes it. */
(() => {
const css = `
#g3{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;border:0;padding:0;background:#060606;color:#f4f7fb;overflow:clip}
#g3[open]{animation:g3in .6s ease both}
@keyframes g3in{from{opacity:0;transform:scale(.85)}}
#g3 .stage{position:absolute;inset:0;overflow:clip;perspective:1100px;touch-action:none;cursor:grab;background:#060606}
#g3 .floor{position:absolute;left:50%;top:66%;width:0;height:0;transform-style:preserve-3d;transform:rotateX(42deg)}
#g3 .floor::before{content:"";position:absolute;left:-1600px;top:-2600px;width:3200px;height:3800px;transform:translateZ(-2px);background:repeating-linear-gradient(#ffffff14 0 1px,transparent 1px 120px),repeating-linear-gradient(90deg,#ffffff14 0 1px,transparent 1px 120px)}
#g3 .group{position:absolute;width:var(--w);margin-left:calc(var(--w)/-2);display:grid;grid-template-columns:1fr 1fr;gap:6px;padding:0;border:0;background:none;color:inherit;cursor:pointer;transition:transform .35s}
#g3 .group:hover,#g3 .group:focus-visible{transform:translateZ(70px);outline:2px solid #C7F36B;outline-offset:8px}
#g3 .group b{position:absolute;left:0;top:100%;margin-top:12px;background:#C7F36B;color:#070c14;padding:2px 12px;border-radius:99px;opacity:0;white-space:nowrap}
#g3 .group:hover b,#g3 .group:focus-visible b{opacity:1}
#g3 .thumb{position:relative;display:block;aspect-ratio:8/11;overflow:hidden;background:#161616}
#g3 .thumb>video,#g3 .thumb>img{position:absolute;inset:0;display:block;width:100%;height:100%;max-height:none;margin:0;border-radius:0;object-fit:cover;pointer-events:none}
#g3 .thumb em{position:absolute;inset:40% 6px auto;text-align:center;font-size:13px;font-style:normal}
#g3 .sheet{position:absolute;inset:0;overflow:auto;padding:88px 20px 40px;background:#060606f5;animation:g3in .45s ease both}
#g3 .inner{width:min(960px,100%);margin:auto}
#g3 .list{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:16px;margin-top:20px}
#g3 .card{border:0;background:none;color:inherit;text-align:left;cursor:pointer;font:500 17px Manrope,sans-serif;transition:transform .25s}
#g3 .card:hover,#g3 .card:focus-visible{transform:translateY(-8px)}
#g3 .card .thumb{margin-bottom:8px}
#g3 .sheet>.inner>video{display:block;width:100%;max-height:65vh;margin:16px 0;background:#000}
#g3 .bar{position:absolute;z-index:2;top:14px;left:14px;right:14px;display:flex;justify-content:space-between}
#g3 [hidden]{display:none!important}
.g3-explore{margin-top:4px;justify-self:start;background:#C7F36B;color:#070c14}
#g3 .sheet.forward{animation:g3forward .55s cubic-bezier(.2,.7,.2,1) both}
@keyframes g3forward{from{opacity:0;transform:scale(.45)}}
#g3 .g3-head{position:absolute;z-index:1;top:18px;left:0;right:0;text-align:center;pointer-events:none;text-shadow:0 2px 8px #000}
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
@media(prefers-reduced-motion:reduce){#g3 .vid:hover,#g3 .vid:focus-visible,#g3 .card:hover,#g3 .card:focus-visible{transform:none}#g3,#g3 *{animation:none!important;transition:none!important}}`;

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const button = (cls, text, fn) => { const b = el('button', cls, text); b.type = 'button'; b.onclick = fn; return b; };

document.head.append(el('style', '', css));
const dlg = el('dialog'); dlg.id = 'g3'; dlg.setAttribute('aria-label', 'Video gallery');
const stage = el('div', 'stage'), floor = el('div', 'floor'), flat = el('div', 'sheet'), view = el('div', 'sheet');
const bar = el('div', 'bar'), back = button('btn', '← Back', goBack), toggle = button('btn', 'Simple view', () => { simple = !simple; home(); });
const head = el('div', 'g3-head');
head.append(el('h2', '', 'Explore health claims'), el('p', '', 'Select a video to watch it and view its analysis.'));
dlg.append(head);
let picked = null, from3d = false;
stage.append(floor); bar.append(back, toggle); dlg.append(stage, flat, view, bar); document.body.append(dlg);

let groups = [], level = 'home', group = null, target = 0, pos = 0, max = 0, frame = 0;
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
let simple = calm || !CSS.supports('transform-style', 'preserve-3d');

function thumb(item) {
  const box = el('span', 'thumb');
  const useFrame = () => {
    const v = el('video'); v.muted = true; v.playsInline = true; v.preload = 'metadata';
    v.onerror = () => { v.remove(); box.append(el('em', '', 'Video missing or unsupported')); };
    v.src = item.video + '#t=0.5'; box.prepend(v);
  };
  if (item.thumbnail) {
    const img = el('img'); img.alt = ''; img.onerror = () => { img.remove(); useFrame(); };
    img.src = item.thumbnail; box.prepend(img);
  } else useFrame();
  return box;
}

const card = item => { const c = button(item === picked ? 'card picked' : 'card', '', () => play(item)); c.append(thumb(item), el('span', '', item.title)); return c; };

function build() {
  const narrow = innerWidth < 700;
  const w = narrow ? innerWidth * .76 : Math.min(380, innerWidth * .29);
  const cols = narrow ? [0] : [-(w + 28), 0, w + 28];
  const gap = Math.max(...groups.map(g => Math.min(g.items.length, 4))) > 2 ? w * 1.4 + 50 : w * .7 + 70;
  floor.replaceChildren(...groups.map((g, i) => {
    const b = el('div', 'group');
    const col = i % cols.length, row = Math.floor(i / cols.length);
    const y = -row * gap - (col === 1 ? 60 : 0) - w * .55;
    b.style.cssText = `--w:${w}px;left:${cols[col]}px;top:${y}px`;
        const videos = g.items.slice(0, 4).map(item => {
      const v = button('vid', '', () => {
        floor.querySelectorAll('.picked').forEach(x => x.classList.remove('picked'));
        v.classList.add('picked');
        play(item, true); group = g;
      });
      v.append(thumb(item), el('span', '', item.title));
      return v;
    });
    const label = button('name', g.name + (g.items.length > 4 ? ' (see all)' : ''), () => openGroup(g, b));
    b.append(...videos, label);
    b.addEventListener('focusin', e => { if (e.target.matches(':focus-visible')) move(row * gap); });
    return b;
  }));
  max = Math.max(0, Math.ceil(groups.length / cols.length) - 1) * gap + 120;
}

function tick() {
  pos += (target - pos) * (calm ? 1 : .12);
  floor.style.transform = `rotateX(42deg) translateY(${pos}px)`;
  frame = Math.abs(target - pos) > .5 ? requestAnimationFrame(tick) : 0;
}
function move(to) { target = Math.min(max, Math.max(0, to)); if (!frame) tick(); }

function stop() { view.querySelectorAll('video[controls]').forEach(v => v.pause()); view.replaceChildren(); }

function home() {
  level = 'home'; stop(); view.hidden = true; head.hidden = false;
  stage.hidden = simple; flat.hidden = !simple; toggle.hidden = false;
  toggle.textContent = simple ? '3D view' : 'Simple view';
  if (simple) {
    const inner = el('div', 'inner'), list = el('div', 'list');
    list.append(...groups.flatMap(g => g.items).map(card));
    inner.append(el('h2', '', 'All videos'), list); flat.replaceChildren(inner);
  } else flat.replaceChildren();
}

function show(...nodes) {
  const inner = el('div', 'inner'); inner.append(...nodes);
  stop(); head.hidden = true; view.append(inner); view.hidden = false; view.scrollTop = 0; toggle.hidden = true; back.focus();
}

function openGroup(g, from) {
  const r = from && from.getBoundingClientRect();
  view.style.transformOrigin = r ? `${r.x + r.width / 2}px ${r.y + r.height / 2}px` : 'center';
  view.classList.toggle('forward', !!r);
  level = 'group'; group = g;
  const list = el('div', 'list'); list.append(...g.items.map(card));
  show(el('h2', '', g.name), list);
}

function play(item, direct) {
  picked = item; from3d = !!direct;
  view.classList.remove('forward');
  level = 'video';
  const v = el('video'), msg = el('p'), panel = el('div', 'panel');
  v.controls = true; v.playsInline = true; if (item.thumbnail) v.poster = item.thumbnail;
  v.onerror = () => { v.hidden = true; msg.textContent = 'This video is missing or cannot play: ' + item.video; };
  v.src = item.video; panel.hidden = true;
  const analyse = button('btn analyse', 'View analysis', () => {
    panel.hidden = false;
    if (!Array.isArray(item.analysis)) panel.textContent = 'Analysis not yet available.';
    else if (!item.analysis.length) panel.textContent = 'No health claims were found.';
    else renderResults(item.analysis, panel);
  });
  show(el('h2', '', item.title), v, msg, analyse, panel);
}

function goBack() {
  if (level === 'video' && !simple && from3d) { home(); floor.querySelector('.picked')?.focus({ preventScroll: true }); }
  else if (level === 'video' && !simple) openGroup(group);
  else if (level !== 'home') home();
  else { stop(); dlg.close(); }
}
dlg.addEventListener('cancel', e => { e.preventDefault(); goBack(); });
dlg.addEventListener('keydown', e => {
  if (level !== 'home' || simple) return;
  if (e.key === 'ArrowUp') { e.preventDefault(); move(target + 200); }
  if (e.key === 'ArrowDown') { e.preventDefault(); move(target - 200); }
});

stage.addEventListener('wheel', e => { e.preventDefault(); move(target - e.deltaY); }, { passive: false });
let last = null, dragged = 0;
stage.addEventListener('pointerdown', e => { last = e.clientY; dragged = 0; });
addEventListener('pointermove', e => { if (last === null) return; const d = e.clientY - last; last = e.clientY; dragged += Math.abs(d); move(target + d * 1.6); });
addEventListener('pointerup', () => { last = null; });
addEventListener('pointercancel', () => { last = null; });
stage.addEventListener('click', e => { if (dragged > 8 && e.detail) { e.stopPropagation(); e.preventDefault(); } dragged = 0; }, true);

async function open() {
  dlg.showModal();
  try {
    const res = await fetch('gallery.json', { cache: 'no-store' });
    if (!res.ok) throw new Error('gallery.json not found');
    const items = await res.json(), named = new Map();
    items.forEach((item, i) => {
      const name = item.group || 'Collection ' + (Math.floor(i / 2) + 1);
      if (!named.has(name)) named.set(name, { name, items: [] });
      named.get(name).items.push(item);
    });
    groups = [...named.values()]; target = pos = 0; build(); home(); move(0); tick();
  } catch (err) {
    stage.hidden = true; view.hidden = true; flat.hidden = false;
    flat.textContent = 'The gallery could not load. Check gallery.json.';
    console.error(err);
  }
}

const explore = button('btn g3-explore', 'Explore videos', open);
(document.querySelector('.intake') || document.querySelector('main') || document.body).append(explore);
})();
