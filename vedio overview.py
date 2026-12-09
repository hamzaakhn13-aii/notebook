"""Video Overview: slides (Groq) -> images (Pillow) + narration (gTTS) -> MP4 (ffmpeg)."""
import os, subprocess, tempfile
from core import llm, parse_json, GROUND
from audio_overview import gtts_speak

def gen_video_slides(client, model, ctx, n=6):
    p = (f'Create a {n}-slide video overview. Return JSON: {{"slides":[{{"title":str,"bullets":[2-4 short strings],'
         f'"narration":str (2-3 sentences spoken aloud)}}]}}. First slide is an intro, last is a conclusion.')
    return parse_json(llm(client, model, GROUND + "Return only valid JSON.", f"{p}\n\nSources:\n{ctx}", json_mode=True))["slides"]

def _ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"

def _font(size, bold=False):
    from PIL import ImageFont
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]:
        if os.path.exists(p): return ImageFont.truetype(p, size)
    return ImageFont.load_default(size=size)

def render_slide(title, bullets, idx, total, W=1280, H=720):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), "#101826")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 14, H], fill="#4f8cff")
    def wrap(txt, font, maxw):
        words, lines, cur = txt.split(), [], ""
        for w in words:
            if d.textlength((cur + " " + w).strip(), font=font) <= maxw: cur = (cur + " " + w).strip()
            else: lines.append(cur); cur = w
        return lines + ([cur] if cur else [])
    y = 70
    for ln in wrap(title, _font(54, True), W - 160):
        d.text((80, y), ln, font=_font(54, True), fill="#ffffff"); y += 68
    y += 30
    f = _font(34)
    for b in bullets:
        for k, ln in enumerate(wrap(b, f, W - 220)):
            if k == 0: d.ellipse([80, y + 14, 94, y + 28], fill="#4f8cff")
            d.text((110, y), ln, font=f, fill="#dbe4f5"); y += 46
        y += 14
    d.text((W - 150, H - 50), f"{idx}/{total}", font=_font(24), fill="#7d8aa5")
    return img

def build_video(slides, tts=gtts_speak) -> bytes:
    ff = _ffmpeg()
    with tempfile.TemporaryDirectory() as td:
        segs = []
        for i, s in enumerate(slides, 1):
            png, mp3, seg = (os.path.join(td, f"{i}{e}") for e in (".png", ".mp3", ".mp4"))
            render_slide(s.get("title", ""), s.get("bullets", []), i, len(slides)).save(png)
            open(mp3, "wb").write(tts(s.get("narration") or s.get("title", "."), 0))
            subprocess.run([ff, "-y", "-loop", "1", "-i", png, "-i", mp3, "-c:v", "libx264", "-tune", "stillimage",
                            "-r", "24", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-pix_fmt", "yuv420p", "-shortest", seg],
                           check=True, capture_output=True)
            segs.append(seg)
        lst = os.path.join(td, "list.txt")
        open(lst, "w").write("".join(f"file '{p}'\n" for p in segs))
        out = os.path.join(td, "out.mp4")
        subprocess.run([ff, "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", out],
                       check=True, capture_output=True)
        return open(out, "rb").read()
