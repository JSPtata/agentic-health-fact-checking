"""Local web server with video seeking (byte ranges), which Safari needs."""
import os, re, sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

class Handler(SimpleHTTPRequestHandler):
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
folder = os.path.dirname(os.path.abspath(__file__))
print("Open http://127.0.0.1:8000/clipevidence_gallery.html  (Control+C to stop)")
ThreadingHTTPServer((host, 8000), partial(Handler, directory=folder)).serve_forever()
