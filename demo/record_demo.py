"""Capture the live procurement app and render a narrated, captioned demo."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time
import wave
import base64
import tempfile
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg
import websocket

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "demo-artifacts"
OUT.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / "src"))
BASE = os.environ.get("AMBER_DEMO_URL", "http://127.0.0.1:8010")
CHROME = Path("C:/Program Files/Google/Chrome/Application/chrome.exe")
SCENES = [
    ("Opening", "Track 03 builds procurement specialists Amber can call when a sourcing decision needs focused evidence work.", "risk", None),
    ("Synthetic evidence", "This demonstration uses authored synthetic bids and sourcebooks. Each visible finding links to its cited record and location.", "risk", "bids"),
    ("Bid leveling", "BluePeak has the lowest raw quote at seven hundred sixty-eight thousand dollars, but excludes required scope. It is not comparable yet.", "risk", "bids"),
    ("Spec compliance", "The supplied submittal shows fifty kiloamp fault rating against a sixty-five kiloamp requirement. Another required value is unstated.", "risk", "spec"),
    ("Vendor qualification", "Qualification evidence is evaluated as supplied. A flagged record stays flagged, and missing records stay unknown rather than being guessed.", "risk", "vendors"),
    ("Delivery risk", "Delivery dates are checked against the required on-site date. One commitment is late and one is missing, so both need follow-up.", "risk", "delivery"),
    ("Review and sources", "The review queue combines source-backed findings. The risk case has no vendor passing every supplied gate, and a person makes the award decision.", "risk", "review"),
    ("Local, auditable checks", "The specialist checks run as deterministic Python with no external model call or API fee. Every finding carries confidence and a source for a person to verify.", "risk", "review"),
    ("Clean scenario", "Now the clean synthetic case passes the supplied evidence gates. The suite presents Vendor BluePeak as a conditional candidate, pending human approval.", "clean", "review"),
    ("Common-scope pricing", "In the leveling example, BluePeak's seven hundred sixty-eight thousand dollar base quote is missing two items. Its cited add-alternates add seventy-seven thousand dollars, making its comparable total eight hundred forty-five thousand. Aster's eight hundred forty-two thousand is lower on the same scope; the award remains a human decision.", "levelled", "bids"),
    ("Lead-time range", "Twelve clearly synthetic completed orders produce a 171.5-day median and an empirical percentile range. The sample-size score is not calibrated probability, so this remains an advisory estimate for human validation.", "levelled", "lead"),
    ("Product alternatives", "The supplied catalog records are synthetic. Candidate A meets the explicit values after voltage normalization from volts to kilovolts; Candidate B falls short on short-circuit rating. An engineer must approve any substitution.", "levelled", "product"),
    ("PDF and spreadsheet reader", "The local reader extracts selectable PDF page text and spreadsheet rows with locations. The file is kept in memory, and a person still maps and verifies the values before specialist analysis.", "levelled", "ingest"),
    ("Human review handoff", "The historical range and both product alternatives enter the review queue. Amber keeps the candidate result advisory and leaves the final purchasing decision with a qualified person.", "levelled", "review"),
    ("Interfaces and limits", "The specialists and source reader are available through the local HTTP app, while each specialist can be called over MCP. Live vendor search, scanned-document OCR, and fully automatic package normalization are not included.", "levelled", "review"),
    ("Close", "Six procurement specialists share structured, source-grounded results. Our evaluation uses four authored synthetic scenarios. It checks expected rule behavior and traceability, not accuracy across real supplier packages.", "levelled", None),
]

class ChromeCDP:
    def __init__(self, ws_url: str):
        self.ws = websocket.create_connection(ws_url, timeout=15, suppress_origin=True)
        self.serial = 0
    def call(self, method: str, params: dict | None = None) -> dict:
        self.serial += 1
        ident = self.serial
        self.ws.send(json.dumps({"id": ident, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == ident:
                if "error" in msg: raise RuntimeError(f"CDP {method}: {msg['error']}")
                return msg.get("result", {})
    def js(self, expression: str):
        result = self.call("Runtime.evaluate", {"expression": expression, "returnByValue": True, "awaitPromise": True})
        if result.get("exceptionDetails"): raise RuntimeError(result["exceptionDetails"].get("text", "Browser script failed"))
        return result.get("result", {}).get("value")
    def navigate(self, url: str):
        result = self.call("Page.navigate", {"url": url})
        if result.get("errorText"): raise RuntimeError(f"Chrome navigation failed: {result['errorText']}")
        until = time.time() + 20
        while time.time() < until:
            if self.js("document.readyState==='complete'"): return
            time.sleep(.1)
        raise RuntimeError(f"Navigation timed out: {url}")
    def screenshot(self) -> bytes:
        return base64.b64decode(self.call("Page.captureScreenshot", {"format": "png"})["data"])
    def close(self): self.ws.close()

def start_browser():
    profile = Path(tempfile.mkdtemp(prefix="amber-demo-chrome-"))
    port_file = profile / "DevToolsActivePort"
    proc = subprocess.Popen([str(CHROME), "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
        "--remote-allow-origins=*", "--allow-file-access-from-files", f"--user-data-dir={profile}", "--window-size=1440,1050"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.time() + 30
    while time.time() < deadline and proc.poll() is None and not port_file.exists(): time.sleep(.1)
    if not port_file.exists(): raise RuntimeError("Chrome did not expose its local DevTools endpoint")
    port = int(port_file.read_text().splitlines()[0])
    targets = json.loads(urlopen(f"http://127.0.0.1:{port}/json", timeout=5).read())
    target = next(t for t in targets if t.get("type") == "page")
    return proc, profile, port, ChromeCDP(target["webSocketDebuggerUrl"])

def ffmpeg(*args: str, input_bytes: bytes | None = None) -> bytes:
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    return subprocess.run([exe, *args], input=input_bytes, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True).stdout

def local_narration(texts: list[str]) -> list[bytes]:
    text_file = OUT / "narration-script.json"
    text_file.write_text(json.dumps(texts, ensure_ascii=False), encoding="utf-8")
    ps = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
        str(ROOT / "demo" / "narrate.ps1"), "-InputJson", str(text_file), "-OutputDir", str(OUT)],
        text=True, capture_output=True, timeout=120)
    if ps.returncode:
        raise RuntimeError("Windows offline narration failed: " + ps.stderr[-1000:])
    return [(OUT / f"voice-{i:02d}.wav").read_bytes() for i in range(1, len(texts)+1)]

def fit_screenshot(png: bytes) -> Image.Image:
    source = Image.open(io.BytesIO(png)).convert("RGB")
    canvas = Image.new("RGB", (1920, 1080), (13, 18, 26))
    source.thumbnail((1840, 890), Image.Resampling.LANCZOS)
    x, y = (1920-source.width)//2, 108
    canvas.paste(source, (x, y))
    return canvas

def main() -> None:
    video = OUT / "amber-track03-demo.webm"
    video.unlink(missing_ok=True)
    wavs = local_narration([scene[1] for scene in SCENES])
    proc, profile, port, browser = start_browser()
    browser.call("Page.enable")
    browser.call("Runtime.enable")
    browser.call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 1050, "deviceScaleFactor": 1, "mobile": False})
    images: list[Image.Image] = []
    srt: list[str] = []
    timestamp = 0.0
    active_scenario = None
    try:
        browser.navigate(BASE)
        until = time.time() + 20
        while time.time() < until and not browser.js("document.querySelector('#project')?.textContent !== 'Loading…'"): time.sleep(.1)
        for index, (title, caption, scenario, section) in enumerate(SCENES, 1):
            if browser.js("document.getElementById('case').value") != scenario:
                browser.js(f"document.getElementById('case').value='{scenario}';document.getElementById('case').dispatchEvent(new Event('change'))")
                time.sleep(.4)
            if active_scenario != scenario:
                browser.js("document.getElementById('run').click()")
                deadline = time.time() + 75
                while time.time() < deadline:
                    if browser.js("!document.getElementById('run').disabled && !document.getElementById('brief').classList.contains('hidden')"): break
                    time.sleep(.2)
                else: raise RuntimeError("The package review did not finish before timeout")
                active_scenario = scenario
            if section == "ingest" and not browser.js("!document.getElementById('ingest-results').classList.contains('hidden')"):
                sample_path = ROOT / "data" / "source_docs" / "SYNTH-DC-004-bid-tab.xlsx"
                encoded = base64.b64encode(sample_path.read_bytes()).decode("ascii")
                expression = "(()=>{const raw=atob(" + json.dumps(encoded) + ");const bytes=Uint8Array.from(raw,c=>c.charCodeAt(0));const file=new File([bytes],'SYNTH-DC-004-bid-tab.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});const transfer=new DataTransfer();transfer.items.add(file);const input=document.getElementById('source-file');input.files=transfer.files;return input.files.length===1})()"
                if not browser.js(expression): raise RuntimeError("Could not select the synthetic workbook for the source-reader demo")
                browser.js("document.getElementById('ingest').click()")
                deadline = time.time() + 15
                while time.time() < deadline and browser.js("document.getElementById('ingest-results').classList.contains('hidden')"):
                    time.sleep(.1)
                if browser.js("document.getElementById('ingest-results').classList.contains('hidden')"):
                    raise RuntimeError("The XLSX source-reader example did not finish")
            if section:
                browser.js(f"(()=>{{const panel=document.getElementById('sec-{section}');panel.open=true;const evidence=panel.querySelector('details.evidence');if(evidence)evidence.open=true;panel.scrollIntoView({{block:'start'}})}})()")
                time.sleep(.25)
            else:
                browser.js("window.scrollTo(0,0)")
            shot = browser.screenshot()
            frame = fit_screenshot(shot)
            draw = ImageDraw.Draw(frame, "RGBA")
            draw.rounded_rectangle((50, 32, 1870, 98), radius=18, fill=(9, 13, 20, 240))
            draw.text((78, 52), f"AMBER  /  TRACK 03                                      {index:02d}  {title.upper()}", fill=(244, 178, 91), font=ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 25))
            draw.rectangle((0, 930, 1920, 1080), fill=(8, 12, 19, 242))
            # Wrap the caption into two comfortable lines.
            font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 31)
            words, lines, line = caption.split(), [], ""
            for word in words:
                test = (line + " " + word).strip()
                if draw.textbbox((0, 0), test, font=font)[2] > 1770:
                    lines.append(line); line = word
                else: line = test
            if line: lines.append(line)
            for row, line in enumerate(lines[:2]):
                draw.text((78, 958 + row*43), line, font=font, fill=(255,255,255))
            images.append(frame)
            print(f"Captured scene {index}/{len(SCENES)}: {title}", flush=True)
    except Exception:
        browser.close()
        proc.terminate()
        raise

    # Join the voice segments, keeping a short readable pause between scenes.
    audio_path = OUT / "narration.wav"
    with wave.open(io.BytesIO(wavs[0]), "rb") as first:
        params = first.getparams()
    silence = b"\0" * int(params.framerate * params.nchannels * params.sampwidth * .35)
    with wave.open(str(audio_path), "wb") as out:
        out.setparams(params)
        for index, blob in enumerate(wavs):
            with wave.open(io.BytesIO(blob), "rb") as clip:
                if clip.getparams()[:3] != params[:3]:
                    raise RuntimeError("Local narration returned inconsistent WAV formats")
                raw = clip.readframes(clip.getnframes())
                duration = clip.getnframes()/params.framerate
            out.writeframes(raw)
            start, end = timestamp, timestamp + duration
            srt.append(f"{index+1}\n{stamp(start)} --> {stamp(end)}\n{SCENES[index][1]}\n")
            timestamp = end + .35
            if index < len(wavs)-1: out.writeframes(silence)
    (OUT / "amber-track03-demo.srt").write_text("\n".join(srt), encoding="utf-8")

    frames = []
    durations = []
    for i, (frame, blob) in enumerate(zip(images, wavs), 1):
        frame_path = OUT / f"scene-{i:02d}.png"
        frame.save(frame_path)
        frames.append(frame_path)
        with wave.open(io.BytesIO(blob), "rb") as clip:
            durations.append(clip.getnframes()/params.framerate)
    browser.close()
    proc.terminate()
    concat = OUT / "frames.ffconcat"
    lines = ["ffconcat version 1.0"]
    for index, (frame_path, duration) in enumerate(zip(frames, durations)):
        hold = duration + .35 if index < len(durations)-1 else duration
        lines.extend([f"file '{frame_path.resolve().as_posix()}'", f"duration {hold:.3f}"])
    lines.append(f"file '{frames[-1].resolve().as_posix()}'")
    concat.write_text("\n".join(lines)+"\n", encoding="utf-8")
    ffmpeg("-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(audio_path),
        "-r", "15", "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "2500k",
        "-pix_fmt", "yuv420p", "-c:a", "libopus", "-b:a", "128k", "-shortest", str(video))
    if not video.is_file() or video.stat().st_size == 0: raise RuntimeError("FFmpeg did not produce the narrated demo")
    for path in [audio_path, OUT / "narration-script.json", concat, *frames, *OUT.glob("voice-*.wav")]:
        path.unlink(missing_ok=True)
    print(json.dumps({"video": str(video), "captions": str(OUT / 'amber-track03-demo.srt'), "seconds": round(timestamp, 1), "bytes": video.stat().st_size}, indent=2))

def stamp(seconds: float) -> str:
    ms = round(seconds*1000)
    h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

if __name__ == "__main__": main()
