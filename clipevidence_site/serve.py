"""Local web server with video seeking (byte ranges), which Safari needs."""
import hashlib, json, os, re, shutil, subprocess, sys, threading, time, urllib.parse, urllib.request, uuid
from pathlib import Path
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
JOBS = ROOT / "data" / "processed" / "web-jobs"
MODEL, LIMIT = "qwen3:4b", 200 * 1024 * 1024
EXTS = {".mp4", ".mov", ".webm", ".m4v", ".mkv"}
busy = threading.Lock()
child = None

def save(folder, job):
    tmp = folder / "job.tmp"
    tmp.write_text(json.dumps(job, indent=2))
    os.replace(tmp, folder / "job.json")

def all_jobs():
    found = []
    for p in JOBS.glob("*/job.json"):
        try:
            found.append(json.loads(p.read_text()))
        except (OSError, ValueError):
            pass
    return sorted(found, key=lambda j: j["created"])

def check_setup():
    if not (ROOT / ".venv/bin/python").exists():
        return "Missing .venv/bin/python in the project folder."
    if not os.environ.get("NCBI_EMAIL"):
        return 'PubMed needs a contact email. Stop the server, run export NCBI_EMAIL="you@example.com", start it again.'
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            return tool + " is not installed or not on PATH."
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as r:
            names = [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError):
        return "Ollama is not running. Open the Ollama app, then try again."
    if MODEL not in names:
        return f"The model is missing. Run: ollama pull {MODEL}"

sys.path.insert(0, str(ROOT / "scripts"))
import claim_reference

def add_drafts(run, report):
    for row in report.get("claims", []):
        key = hashlib.sha256(row.get("claim_id", "").encode()).hexdigest()[:16]
        path = run / "claims" / key / "verification/assessment-draft.json"
        if row.get("verdict") is not None or not path.is_file():
            continue
        try:
            draft = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if draft.get("claim", {}).get("claim_text") != row.get("claim_text"):
            continue
        row["draft_sources"] = [{"source_id": s, "url": f"https://pubmed.ncbi.nlm.nih.gov/{s[5:]}/"}
                                for s in draft.get("sources", {}) if re.fullmatch(r"PMID:\d+", s)]
        row["draft_warnings"] = claim_reference.unstated_strength(row["claim_text"], [draft.get("summary")] + [
            c.get(k) for c in draft.get("criteria", []) for k in ("wording", "rationale")])

def view(job):
    folder = JOBS / job["id"]
    out = dict(job)
    log = folder / "log.txt"
    out["log"] = log.read_text(errors="replace")[-6000:] if log.exists() else ""
    out["folder"] = str(folder / "run")
    out["report"] = None
    report = folder / "run/final-report.json"
    # A report older than the latest attempt is not this attempt's result.
    if job["state"] != "running" and report.exists() and report.stat().st_mtime >= job["started"] - 1:
        try:
            out["report"] = json.loads(report.read_text())
            add_drafts(folder / "run", out["report"])
        except ValueError:
            pass
    return out

def work(folder, job):
    global child
    try:
        cmd = [str(ROOT / ".venv/bin/python"), "-u", "scripts/run_video.py",
               "--video", str(folder / job["input"]), "--run-dir", str(folder / "run")]
        with open(folder / "log.txt", "a") as log:
            child = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL)
            code = child.wait()
        report = folder / "run/final-report.json"
        state = "failed"
        if report.exists() and report.stat().st_mtime >= job["started"] - 1:
            status = json.loads(report.read_text()).get("status")
            if code == 0 or (code == 2 and status == "paused"):
                state = "paused" if status == "paused" else "completed"
        if code < 0:
            state = "interrupted"
        job.update(state=state, exit_code=code)
    except (OSError, ValueError) as error:
        job.update(state="failed", error=str(error))
    finally:
        child = None
        save(folder, job)
        busy.release()

def start(folder, job):
    job.update(state="running", started=time.time(), exit_code=None, error=None)
    save(folder, job)
    threading.Thread(target=work, args=(folder, job), daemon=True).start()

class Handler(SimpleHTTPRequestHandler):
    def reply(self, data, code=200, kind="application/json"):
        body = data if kind != "application/json" else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return (self.client_address[0] == "127.0.0.1" and
                self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost"))

    def do_GET(self):
        if not self.path.startswith("/api/"):
            return super().do_GET()
        if not self.local():
            return self.reply({"error": "Analysis is only available on the Mac itself."}, 403)
        parts = urllib.parse.urlsplit(self.path).path.strip("/").split("/")
        jobs = all_jobs()
        if parts == ["api", "jobs"]:
            return self.reply([{k: j.get(k) for k in ("id", "key", "name", "state")} for j in jobs])
        job = next((j for j in jobs if len(parts) > 2 and j["id"] == parts[2]), None)
        if job and len(parts) == 3:
            return self.reply(view(job))
        md = job and JOBS / job["id"] / "run/final-report.md"
        if job and parts[3:] == ["report"] and md.exists():
            return self.reply(md.read_bytes(), kind="text/plain; charset=utf-8")
        return self.reply({"error": "Not found"}, 404)

    def do_POST(self):
        self.close_connection = True
        # The custom header stops other websites from starting jobs.
        if not self.local() or self.headers.get("X-ClipEvidence") != "1":
            return self.reply({"error": "Analysis can only be started on the Mac itself."}, 403)
        url = urllib.parse.urlsplit(self.path)
        query = dict(urllib.parse.parse_qsl(url.query))
        if url.path not in ("/api/analyze", "/api/resume"):
            return self.reply({"error": "Not found"}, 404)
        if not busy.acquire(blocking=False):
            return self.reply({"error": "Another analysis is running. Wait for it to finish."}, 409)
        started = False
        try:
            problem = check_setup()
            if problem:
                return self.reply({"error": problem}, 503)
            if url.path == "/api/resume":
                job = next((j for j in all_jobs() if j["id"] == query.get("id")), None)
                if not job:
                    return self.reply({"error": "Run not found"}, 404)
                folder = JOBS / job["id"]
            else:
                source = None
                if "video" in query:
                    source = (SITE / query["video"]).resolve()
                    if not source.is_relative_to(SITE / "videos") or not source.is_file():
                        return self.reply({"error": "Gallery video not found."}, 404)
                name = source.name if source else Path(query.get("name", "")).name
                ext = Path(name).suffix.lower()
                size = int(self.headers.get("Content-Length") or 0)
                if ext not in EXTS:
                    return self.reply({"error": "Unsupported file. Use MP4, MOV, WebM, M4V or MKV."}, 415)
                if not source and not 0 < size <= LIMIT:
                    return self.reply({"error": "The video is empty or over 200 MB."}, 413)
                job_id = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
                folder = JOBS / job_id
                folder.mkdir(parents=True)
                stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(name).stem)[:40] or "video"
                target = folder / (stem + ext)
                if source:
                    shutil.copyfile(source, target)
                else:
                    with open(target, "wb") as f:
                        while size:
                            chunk = self.rfile.read(min(size, 1 << 20))
                            if not chunk:
                                shutil.rmtree(folder)
                                return self.reply({"error": "Upload was interrupted."}, 400)
                            f.write(chunk)
                            size -= len(chunk)
                probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                    "stream=codec_type", "-of", "csv=p=0", str(target)], capture_output=True, text=True, timeout=60)
                if probe.returncode or "video" not in probe.stdout:
                    shutil.rmtree(folder)
                    return self.reply({"error": "This file is not a readable video."}, 415)
                job = {"id": job_id, "key": query.get("video", "upload"), "name": name,
                       "input": target.name, "created": time.time()}
            start(folder, job)
            started = True
            return self.reply({"id": job["id"]}, 202)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            return self.reply({"error": str(error)}, 500)
        finally:
            if not started:
                busy.release()

    def log_message(self, fmt, *args):
        if "/api/jobs" not in self.path:
            super().log_message(fmt, *args)

    def send_head(self):
        self.left = None
        path = self.translate_path(self.path)
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if not m or not any(m.groups()) or not os.path.isfile(path):
            return super().send_head()
        size = os.path.getsize(path)
        a, b = m.groups()
        start = int(a) if a else max(size - int(b), 0)
        end = min(int(b), size - 1) if a and b else size - 1
        if start > end:
            self.send_error(416)
            return None
        f = open(path, "rb")
        f.seek(start)
        self.left = end - start + 1
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(self.left))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        return f

    def copyfile(self, source, out):
        try:
            if self.left is None:
                return super().copyfile(source, out)
            while self.left > 0:
                chunk = source.read(min(65536, self.left))
                if not chunk:
                    break
                out.write(chunk)
                self.left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser stopped loading the video

host = "0.0.0.0" if "--phone" in sys.argv else "127.0.0.1"
for job in all_jobs():
    if job["state"] == "running":  # the server stopped during this run
        job["state"] = "interrupted"
        save(JOBS / job["id"], job)
server = ThreadingHTTPServer((host, 8000), partial(Handler, directory=str(SITE)))
print("Open http://127.0.0.1:8000/clipevidence_gallery.html  (Control+C to stop)")
try:
    server.serve_forever()
except KeyboardInterrupt:
    if child:
        child.terminate()
        child.wait()
    for job in all_jobs():
        if job["state"] == "running":
            job["state"] = "interrupted"
            save(JOBS / job["id"], job)
    print("\nStopped.")
