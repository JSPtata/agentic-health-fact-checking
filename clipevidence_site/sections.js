/* ClipEvidence lower sections: three steps, results and About. */
(() => {
const style = document.createElement('style');
style.textContent = `
#how .cards li{height:auto;justify-content:flex-start;padding:18px;border:1px solid #ffffff1f;border-radius:24px;background:#0b111c}
#how .cards li h3{margin-top:18px}
.mock{height:270px;border-radius:16px;background:#05070b;border:1px solid #ffffff14;overflow:hidden;padding:18px;font-size:14px;line-height:1.7;display:flex;flex-direction:column;justify-content:center}
.mock small{color:#a7b2c1;display:block;margin-bottom:8px}
.phone{position:relative;width:138px;height:236px;margin:auto;border:4px solid #303848;border-radius:22px;overflow:hidden;background:linear-gradient(160deg,#245a96,#070c14)}
.phone video{display:block;position:absolute;inset:0;width:100%;height:100%;object-fit:cover;margin:0;border-radius:0}
.phone i{position:absolute;left:44px;top:88px;width:42px;height:42px;border-radius:50%;background:#C7F36B}
.phone i::after{content:"";position:absolute;left:16px;top:12px;border:9px solid transparent;border-left:14px solid #070c14}
.mock mark{background:#C7F36B2e;color:#fff;border-bottom:2px solid #C7F36B}
.doc{background:#f4f7fb;color:#101722;border-radius:10px;padding:16px}
.doc b{display:block;font-size:18px;line-height:1.3;margin-bottom:12px}
.doc span{display:block;height:7px;border-radius:4px;background:#cdd4de;margin:9px 0}
.claim{display:grid;grid-template-columns:3fr 2fr;gap:16px 36px;text-align:left}
.claim small{display:block;color:#a7b2c1;font-size:13px;margin-bottom:4px}
.claim .status{display:inline-block;border:1px solid #C7F36B;border-radius:99px;padding:2px 14px;margin-bottom:16px}
.claim .status.hold{border-color:#ffd27a;color:#ffd27a;border-style:dashed}
.claim .sources a{display:block;margin:0 0 8px;padding:12px 14px;border:1px solid #ffffff24;border-radius:12px;overflow-wrap:anywhere}
#about{display:grid;grid-template-columns:2fr 3fr;gap:32px;align-items:center}
#about h2.title{margin:0}
.about-box{border-left:3px solid #C7F36B;border-radius:0 24px 24px 0;padding:32px;background:radial-gradient(circle at 100% 0,#1668c440,transparent 60%),#0b111c}
.about-box span{display:inline-block;border:1px solid #ffffff3d;border-radius:99px;padding:2px 14px;margin:18px 8px 0 0;font-size:14px}
@media(max-width:820px){.claim,#about{grid-template-columns:1fr}}`;
document.head.append(style);

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };

// Three steps
const mocks = [
  '<div class="phone"><i></i></div>',
  '<small>Example transcript</small><p>“Good morning, everyone. <mark>Drinking lemon water every morning detoxes your liver.</mark> Here is how I make it.”</p>',
  '<small>Source preview</small><div class="doc"><small>NCCIH</small><b>Detoxes and cleanses: what you need to know</b><span></span><span></span><span style="width:65%"></span></div>'
];
document.querySelectorAll('#how .cards li').forEach((li, i) => {
  if (!mocks[i]) return;
  const mock = el('div', 'mock');
  mock.innerHTML = mocks[i]; // fixed text written above, never user data
  li.classList.remove('photo');
  li.replaceChildren(mock, li.querySelector('h3'), li.querySelector('p'));
});
// Show a frame from the first gallery video in the phone, if there is one
fetch('gallery.json').then(r => r.json()).then(items => {
  const v = el('video'); v.muted = true; v.playsInline = true; v.preload = 'metadata';
  v.onerror = () => v.remove();
  v.src = items[0].video + '#t=0.5';
  document.querySelector('.phone')?.prepend(v);
}).catch(() => {});

// Results: same data and function name as before, clearer layout
function card(c) {
  const box = el('article', 'claim'), left = el('div'), right = el('div', 'sources');
  const status = c.status || 'Status not provided';
  const hold = /pause|review.?required|clarification/i.test(status) ? 'status hold' : 'status';
  left.append(el('small', '', 'Claim from the video'), el('h3', '', c.claim || 'Claim text not provided'),
    el('small', '', 'Review status'), el('span', hold, status),
    el('small', '', 'Explanation'), el('p', '', c.explanation || 'No explanation saved.'));
  right.append(el('small', '', 'Research sources'));
  const sources = (c.sources || []).filter(s => /^https?:\/\//.test(s.url));
  sources.forEach(s => {
    const a = el('a', '', s.title || s.url);
    a.href = s.url; a.target = '_blank'; a.rel = 'noopener';
    right.append(a);
  });
  if (!sources.length) right.append(el('p', '', 'No research sources available.'));
  box.append(left, right);
  return box;
}
const results = document.getElementById('results');
window.renderResults = (claims, target = results) => {
  if (target === results) document.getElementById('tag').textContent = 'Results for your video';
  target.replaceChildren(...claims.map(card));
};

// Restyle the built-in example
const sample = results.querySelector('article');
if (sample && document.getElementById('tag').textContent.startsWith('Example')) {
  results.replaceChildren(card({
    claim: sample.querySelector('h3').textContent.replace(/[“”]/g, ''),
    status: 'Needs evidence review',
    explanation: 'A real result would explain what the research says, how strong it is, and where it is uncertain.',
    sources: [...sample.querySelectorAll('a')].map(a => ({ title: a.textContent, url: a.href }))
  }));
}

// About
const about = document.getElementById('about');
const text = about.querySelector('p');
const box = el('div', 'about-box');
text.style.maxWidth = 'none';
box.append(text, el('span', '', 'Development project'), el('span', '', 'Not clinically validated'));
if (!/development project/i.test(text.textContent)) text.prepend('ClipEvidence is a development project. ');
about.append(box);
})();
