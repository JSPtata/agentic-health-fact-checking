/* Connects uploads and gallery videos to the local runner. Shows only what the runner reports. */
(() => {
const style = document.createElement('style');
style.textContent = `
.ce{margin-top:18px;text-align:left}
.ce .row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.ce .start{background:#C7F36B;color:#070c14}
.ce button:disabled{opacity:.5;cursor:wait}
.ce pre{max-height:180px;overflow:auto;background:#05070b;border:1px solid #ffffff1f;border-radius:10px;padding:12px;margin:12px 0;font:12px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.ce article{border:1px solid #ffffff24;border-left:5px solid #C7F36B;border-radius:12px;padding:18px;margin-top:14px;background:#0b111c}
.ce article.clarify{border-color:#ffd27a;border-style:dashed}
.ce article.review{border-color:#ffa04d}
.ce h3,.ce h4{margin:8px 0}
.ce a{color:#4fb3ff;text-decoration:underline;overflow-wrap:anywhere}
.ce .badge{display:inline-block;border:1px solid #ffffff55;border-radius:99px;padding:2px 12px;font-size:14px}
.ce small{display:block;color:#a7b2c1;overflow-wrap:anywhere}
#view,#start,#analysis,#g3 .analyse,#g3 .sheet .panel{display:none!important}`;
document.head.append(style);

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const btn = (text, fn, cls = 'btn') => { const b = el('button', cls, text); b.type = 'button'; b.onclick = fn; return b; };
const words = s => String(s || 'unknown').replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
const pubmed = id => `https://pubmed.ncbi.nlm.nih.gov/${id}/`;
const link = (text, href) => { const a = el('a', '', text); a.href = href; a.target = '_blank'; a.rel = 'noopener'; return a; };

async function api(url, options) {
  let res;
  try { res = await fetch(url, options); } catch { throw new Error('Cannot reach the server. Is serve.py running?'); }
  const data = await res.json().catch(() => ({ error: 'This server cannot run analysis. Start the new serve.py.' }));
  if (!res.ok) throw new Error(data.error);
  return data;
}

function claimCard(row) {
  const status = row.status || '';
  const box = el('article', /clarification/.test(status) ? 'clarify' : /review|retry|pause/.test(status) ? 'review' : '');
  box.append(el('span', 'badge', words(status)), el('h3', '', row.claim_text),
    el('p', '', 'Verdict: ' + (row.verdict ? words(row.verdict) : 'None reached')));
  const why = row.error || row.clarification_reason || row.adjudication?.summary;
  const t = row.source_time;
  if (t) box.append(el('small', '', `In the video: ${Math.round(t.start)}s to ${Math.round(t.end)}s`));
  const ref = row.reference;
  if (ref) box.append(el('small', '', `“${ref.phrase}” read as “${ref.resolved_to}”, from: “${ref.quote}”`));
  box.append(el('p', '', why || 'The runner saved no explanation for this claim.'));
  let sources = 0;
  for (const c of row.adjudication?.criteria || []) {
    box.append(el('h4', '', c.wording + ': ' + words(c.conclusion)), el('p', '', c.rationale));
    for (const cite of c.citations || []) {
      const id = String(cite.source_id), pmid = id.match(/^PMID:(\d+)$/);
      const line = el('p');
      line.append(pmid ? link(id, pubmed(pmid[1])) : /^https?:/.test(id) ? link(id, id) : el('span', '', id), el('small', '', cite.quote));
      box.append(line); sources++;
    }
  }
  for (const search of row.exploratory_retrieval?.explorations || []) {
    const line = el('p', '', 'Exploratory candidates (not verified), ' + search.interpretation + ': ');
    for (const id of search.usable_pmids || []) { line.append(link('PMID ' + id, pubmed(id)), ' '); sources++; }
    box.append(line);
  }
  if (row.draft_sources?.length) {
    box.append(el('h4', '', 'Draft sources — review pending'),
      el('small', '', 'Used in an unapproved draft. They do not support any verdict.'));
    for (const s of row.draft_sources) {
      const line = el('p'); line.append(link(s.source_id, s.url)); box.append(line); sources++;
    }
    if (row.draft_warnings?.length) box.append(el('small', '', 'The draft uses wording the speaker did not: ' + row.draft_warnings.join(', ')));
  }
  if (!sources) box.append(el('small', '', 'No research sources saved for this claim.'));
  return box;
}

function headline(job) {
  if (job.state === 'running') return 'Processing';
  if (job.state === 'interrupted') return 'Interrupted';
  if (job.state === 'failed' || !job.report) return 'Failed';
  const statuses = job.report.claims.map(c => c.status);
  const clarify = statuses.some(s => /clarification/.test(s)), review = statuses.some(s => /review|retry/.test(s));
  if (job.state === 'completed') return clarify ? 'Finished, with claims needing clarification' : 'Completed (with evidence limits)';
  return review ? 'Paused: needs review or retry' : clarify ? 'Paused: needs clarification' : 'Paused';
}

// One widget per video. key is "upload" or the gallery video path.
function widget(key, getFile, onResult) {
  const root = el('div', 'ce'), row = el('div', 'row'), out = el('div');
  const message = el('p'); message.setAttribute('role', 'status');
  let timer, current;
  async function show(id) {
    clearTimeout(timer);
    try {
      const job = await api('/api/jobs/' + id);
      if (current !== id) return;
      const running = job.state === 'running';
      startButton.disabled = running;
      message.textContent = headline(job) + ' · ' + job.name;
      out.replaceChildren();
      const log = el('pre', '', job.log || 'Waiting for the runner’s first message…');
      if (running) { out.append(log); log.scrollTop = log.scrollHeight; timer = setTimeout(() => show(id), 2000); return; }
      const report = job.report;
      if (report) {
        out.append(el('small', '', report.scope), el('p', '', 'Runner status: ' + report.status));
        if (report.error) out.append(el('p', '', 'Blocked stage: ' + report.error));
        out.append(...report.claims.map(claimCard), link('Open full report', `/api/jobs/${id}/report`));
      } else {
        out.append(el('p', '', job.error || 'The run stopped before writing a report. The log below shows why.'));
      }
      const details = el('details'); details.append(el('summary', '', 'Run log'), log); details.open = !report;
      out.append(details, el('small', '', 'Saved in: ' + job.folder));
      if (job.state !== 'completed') out.append(btn('Resume this run', () => post('/api/resume?id=' + id)));
      onResult?.();
    } catch (e) {
      message.textContent = e.message;
      timer = setTimeout(() => show(id), 5000);
    }
  }
  async function post(url, body) {
    startButton.disabled = true;
    message.textContent = 'Sending to the local server…';
    try {
      const { id } = await api(url, { method: 'POST', headers: { 'X-ClipEvidence': '1' }, body });
      current = id; show(id);
    } catch (e) { message.textContent = e.message; startButton.disabled = false; }
  }
  const startButton = btn('Start analysis', () => {
    const file = getFile?.();
    if (key !== 'upload') post('/api/analyze?video=' + encodeURIComponent(key));
    else if (file) post('/api/analyze?name=' + encodeURIComponent(file.name), file);
    else message.textContent = 'Choose a video first.';
  }, 'btn start');
  const viewButton = btn('View analysis', async () => {
    try {
      const job = (await api('/api/jobs')).filter(j => j.key === key).pop();
      const saved = key === 'upload' ? null : (await (await fetch('gallery.json', { cache: 'no-store' })).json()).find(i => i.video === key)?.analysis;
      if (job) { current = job.id; await show(job.id); }
      else { out.replaceChildren(); message.textContent = saved ? '' : 'Analysis not yet available.'; }
      if (saved) {
        const box = el('div'); renderResults(saved, box);
        out.append(el('h4', '', 'Previously saved analysis'), box);
      }
    } catch (e) { message.textContent = e.message; }
  });
  row.append(startButton, viewButton);
  root.append(row, message, out);
  // Reconnect to the latest run after a refresh or when reopening a video
  api('/api/jobs').then(jobs => {
    const job = jobs.filter(j => j.key === key).pop();
    if (job && !current) { current = job.id; show(job.id); }
  }).catch(e => { message.textContent = e.message; });
  return root;
}

// Homepage upload
let chosen = null;
const panel = document.querySelector('#evidence .panel');
const example = () => { document.getElementById('tag').hidden = true; document.getElementById('results').hidden = true; };
const home = widget('upload', () => chosen, example);
panel.append(home);
window.handle = file => {
  if (!file) return;
  const status = document.getElementById('status'), video = document.getElementById('preview');
  if (!file.type.startsWith('video/') && !/\.(mp4|mov|webm|m4v|mkv)$/i.test(file.name)) { status.textContent = 'That file is not a video.'; return; }
  chosen = file;
  URL.revokeObjectURL(video.src);
  video.src = URL.createObjectURL(file); video.style.display = 'block';
  status.textContent = file.name + ' selected. ';
  status.append(btn('Analyze this video', () => { panel.scrollIntoView({ behavior: 'smooth' }); home.querySelector('.start').click(); }, 'btn'));
};

// Simple gallery player
const openOriginal = window.openClip;
window.openClip = item => {
  openOriginal(item);
  document.querySelector('#player .ce')?.remove();
  document.getElementById('player').append(widget(item.video));
};

// 3D gallery player: attach to each video as it opens
const dialog = document.getElementById('g3');
if (dialog) new MutationObserver(() => {
  const video = dialog.querySelector('.sheet video[controls]');
  if (video && !video.parentElement.querySelector('.ce')) video.parentElement.append(widget(video.getAttribute('src')));
}).observe(dialog, { childList: true, subtree: true });
})();
