"""Audio Overview: two-host podcast script (Groq) + text-to-speech (gTTS)."""
import io
from core import llm, parse_json, GROUND

def gen_audio_script(client, model, ctx, turns=12):
    p = (f'Write a lively podcast "Deep Dive" between two hosts, Alex and Sam, explaining the sources in ~{turns} turns. '
         'Conversational, with analogies and light banter, no stage directions. '
         'Return JSON: {"script":[{"speaker":"Alex"|"Sam","text":str}]}')
    s = parse_json(llm(client, model, GROUND + "Return only valid JSON.", f"{p}\n\nSources:\n{ctx}", json_mode=True, temperature=0.7))["script"]
    return [t for t in s if t.get("text")]

def gtts_speak(text: str, voice: int = 0) -> bytes:
    """Default TTS (Google, free). voice 0/1 -> different accents so hosts sound distinct."""
    from gtts import gTTS
    buf = io.BytesIO()
    gTTS(text=text, lang="en", tld=["com", "co.uk"][voice % 2]).write_to_fp(buf)
    return buf.getvalue()

def build_audio(script, tts=gtts_speak) -> bytes:
    voices, out = {}, io.BytesIO()
    for t in script:
        v = voices.setdefault(t["speaker"], len(voices))
        out.write(tts(t["text"], v))  # concatenated MP3 frames play back-to-back
    return out.getvalue()
