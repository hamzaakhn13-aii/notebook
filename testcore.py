import sys, json, io, subprocess; sys.path.insert(0, ".")
import core, audio_overview as ao, video_overview as vo

# fake LLM client
class FakeClient:
    class chat:
        class completions:
            @staticmethod
            def create(model, messages, temperature, response_format=None):
                u = messages[-1]["content"]
                if "multiple-choice" in u: out = '```json\n{"questions":[{"question":"Q?","options":["a","b","c","d"],"answer_index":2,"explanation":"e"},{"question":"bad","options":["a"],"answer_index":9}]}\n```'
                elif "mind map" in u: out = json.dumps({"title":"Root","children":[{"title":'A "x"',"children":[{"title":"A1","children":[]}]},{"title":"B"}]})
                elif "podcast" in u: out = json.dumps({"script":[{"speaker":"Alex","text":"Hi there."},{"speaker":"Sam","text":"Hello!"},{"speaker":"Alex","text":"Let's go."}]})
                elif "video overview" in u: out = json.dumps({"slides":[{"title":"Intro to a very long title that should wrap across lines nicely","bullets":["one point that is quite long and needs to wrap around","two"],"narration":"Welcome."},{"title":"End","bullets":["bye"],"narration":"Thanks."}]})
                else: out = "ANSWER [Source 1]"
                M = type("M", (), {"content": out}); C = type("C", (), {"message": M})
                return type("R", (), {"choices": [C]})

c, m = FakeClient(), "x"
text = ("Photosynthesis converts light into chemical energy in chloroplasts. " * 40 + "Mitochondria produce ATP through respiration. " * 40) * 5
chunks = core.chunk_text(text); assert len(chunks) > 5
assert "Mitochondria" in core.retrieve("what makes ATP?", chunks, 2)[0][1]
assert len(core.sample_context(chunks, 5000)) <= 5200
assert core.chat_answer(c, m, "q", chunks, [("user", "hi")]).startswith("ANSWER")
qs = core.gen_quiz(c, m, "ctx"); assert len(qs) == 1 and qs[0]["answer_index"] == 2   # filters bad q, strips fences
dot = core.mindmap_to_dot(core.gen_mindmap(c, m, "ctx")); assert dot.count("->") == 3 and 'A \'x\'' in dot
script = ao.gen_audio_script(c, m, "ctx"); assert len(script) == 3

def fake_tts(text, voice):  # 1s silent mp3 via ffmpeg, no network
    return subprocess.run([vo._ffmpeg(), "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "1", "-f", "mp3", "-"],
                          capture_output=True, check=True).stdout
audio = ao.build_audio(script, fake_tts); assert len(audio) > 3000
slides = vo.gen_video_slides(c, m, "ctx")
vid = vo.build_video(slides, fake_tts); assert vid[4:8] == b"ftyp", "not mp4"
open("/tmp/test.mp4", "wb").write(vid)
vo.render_slide(slides[0]["title"], slides[0]["bullets"], 1, 2).save("/tmp/slide.png")
# file extraction
import docx; d = docx.Document(); d.add_paragraph("hello docx"); b = io.BytesIO(); d.save(b)
assert "hello docx" in core.extract_text("a.docx", b.getvalue()); assert core.extract_text("a.txt", b"hi") == "hi"
print("ALL CORE TESTS PASSED", len(vid), "byte video")
