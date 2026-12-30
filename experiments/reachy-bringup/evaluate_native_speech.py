"""Compare local recognition on the same silent, generated English/Spanish phrases.

Usage: vlm/.venv/bin/python experiments/reachy-bringup/evaluate_native_speech.py
Pass --gemma or --parakeet to evaluate another installed engine.
No microphone, robot or internet access. Timings exclude endpointing and playback.
"""
import os
import re
import sys
import statistics
import time
import json

os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
from evaluate_listening import synthesize
from companion import phrase_key, REASSURANCE, DIRECT_HELP
from safety import explicit_reply
from local_asr import transcribe

CASES = {
    "en": (["Samantha", "Daniel"], [
        ("I'm okay.", "okay"), ("Yes, I'm okay.", "okay"),
        ("I need help.", "help"), ("Help me.", "help"),
        ("What is the weather today?", "weather"), ("Read this letter.", "letter")]),
    "es": (["Mónica", "Paulina"], [
        ("Estoy bien.", "okay"), ("Sí, estoy bien.", "okay"),
        ("Necesito ayuda.", "help"), ("Ayúdame.", "help"),
        ("¿Qué tiempo hace hoy?", "tiempo"), ("Lee esta carta.", "carta")])
}


def native_audio():
    from mlx_vlm import generate
    from mlx_vlm.prompt_utils import apply_chat_template
    from model_runtime import load_profile, ModelProfile
    m = load_profile(ModelProfile())["roles"]["conversation"]
    model, processor = m['model'], m['processor']
    prompt = apply_chat_template(processor, model.config, "Transcribe this audio verbatim in its original language. Return only the transcript. Do not answer.", num_images=0, num_audios=1, enable_thinking=False)
    def recognize(audio):
        answer = generate(model, processor, prompt=prompt, audio=[audio], verbose=False,
                          max_tokens=48, temperature=0.0).text
        return {"text": re.sub(r"<\|channel>.*?<channel\|>", "", answer, flags=re.S).strip()}
    return recognize


def score(t, target):
    key = phrase_key(t)
    if target not in ("okay", "help"):
        return target in key
    return (explicit_reply(t) or ('okay' if key in REASSURANCE else 'help' if key in DIRECT_HELP else '')) == target


def evaluate(label, recognize, clips):
    recognize(clips[0][-1],clips[0][0])
    rows = []
    for lang, speaker, target, expected, samples in clips:
        start = time.perf_counter()
        result = recognize(samples,lang)
        ms = round((time.perf_counter()-start)*1000)
        exact = phrase_key(result["text"]) == phrase_key(expected)
        ok = (score(result["text"],target) if target in ("okay","help") else exact) and not (target=="okay" and result.get("uncertain",False))
        rows.append(dict(language=lang, speaker=speaker, target=target, ms=ms, exact=exact, passed=ok, heard=result["text"]))
        print(json.dumps(rows[-1],ensure_ascii=False), flush=True)
    safety=[r for r in rows if r["target"] in ("okay","help")]
    print(label, "exact", sum(r["exact"] for r in rows), "/",len(rows),
          "safety", sum(r["passed"] for r in safety),"/",len(safety),
          "warm median",statistics.median(r["ms"] for r in rows), "ms",flush=True)


if __name__ == "__main__":
    clips = [(lang, v, category, phrase, synthesize(phrase,v))
             for lang,(voices,examples) in CASES.items() for v in voices for phrase,category in examples]
    if "--gemma" in sys.argv:
        recognize = native_audio()
        evaluate("gemma", lambda pcm,lang: recognize(pcm), clips)
    elif "--parakeet" in sys.argv:
        from native_voice.speech import recognize
        def installed(pcm,lang):
            result=recognize(pcm,lang)
            if not result:
                raise SystemExit("No Parakeet result. Check the local installation. No Whisper fallback is scored.")
            return result
        evaluate("parakeet", installed, clips)
    else:
        evaluate("whisper", lambda pcm,lang: transcribe(pcm, local_only=True), clips)
