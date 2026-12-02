"""
agents/retention_script.py - retention polish for Shorts scripts (first 10 seconds).

Takes the script a channel's existing create_script() already produced and upgrades
ONLY the opening: picks the best of several hook patterns, then rewrites the next
~10 seconds as stakes + an open loop. Facts, length and the closing CTA line are kept.

Safe by design: any failure, bad output or failed validation returns the ORIGINAL
script, so this can never block a video run. Costs 2 LLM calls per video.

Kill switches: RETENTION_SCRIPT=0 (all) or RETENTION_SCRIPT_<CHANNEL>=0 (one).
Logs one RETENTION_LOG {...} line per run (pattern + hook) for later A/B analysis.
"""
import json
import os
import re

MAX_HOOK_WORDS = 14

PATTERNS = {
    "curiosity_gap": "Tease a surprising result without revealing it.",
    "shock_fact": "Open with one specific, hard-to-believe number or fact from the facts given.",
    "contrarian": "Say the opposite of what most people believe.",
    "direct_challenge": "Speak to the viewer: 'You've been getting X wrong.'",
    "in_medias_res": "Drop into the middle of the action, no setup.",
    "gentle_question": "Ask a calm, meaningful question the viewer feels personally.",
}

GENERIC_OPENERS = (
    "hello", "hi guys", "hey guys", "welcome", "in this video", "today we",
    "today i", "did you know", "let's talk about", "have you ever wondered",
    "namaste", "namaskar", "swagat", "dosto", "दोस्तों", "नमस्कार",
)

PROFILES = {
    "english": dict(
        style="Casual spoken English, contractions, short punchy sentences, speak to 'you'.",
        patterns=["curiosity_gap", "shock_fact", "contrarian", "direct_challenge"],
        banned=(), rules="Tech/AI audience. Lead with the most surprising fact."),
    "hindi": dict(
        style="Natural Hinglish in Roman script like a Delhi/Mumbai YouTuber. Short lines.",
        patterns=["curiosity_gap", "shock_fact", "in_medias_res", "direct_challenge"],
        banned=(), rules="Experiment style: tease the RESULT first, then what happens."),
    "cricket": dict(
        style="Conversational Hindi in Devanagari script ONLY, high energy cricket-fan commentary.",
        patterns=["shock_fact", "curiosity_gap", "contrarian", "in_medias_res"],
        banned=(), rules="Use only names, scores and stats already in the script. Never invent numbers."),
    "bhakti": dict(
        style="Calm, warm, reverent devotional Hindi (Hinglish Roman, same script as the original).",
        patterns=["gentle_question", "curiosity_gap", "shock_fact"],
        banned=("shocking", "horrifying", "terrifying", "dark secret", "चौंकाने", "डरावना", "खौफनाक"),
        rules=("Reverent tone, no drama or clickbait. No new scripture claims, no promises of "
               "miracles or divine outcomes.")),
}


def _text(r):
    return (getattr(r, "content", r) or "").strip()


def _json(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"[\[{].*[\]}]", text, re.S)
    return json.loads(m.group(0) if m else text)


def _sentences(script):
    return [s for s in re.split(r"(?<=[.!?।])\s+", script.strip()) if s]


def _norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def _enabled(channel):
    if os.getenv("RETENTION_SCRIPT", "1") == "0":
        return False
    return os.getenv(f"RETENTION_SCRIPT_{channel.upper()}", "1") != "0"


def _clean_hook(hook, prof):
    h = hook.strip().lower()
    return (0 < len(hook.split()) <= MAX_HOOK_WORDS
            and not h.startswith(GENERIC_OPENERS)
            and not any(b in h for b in prof["banned"]))


def _pick_hook(prof, topic, facts, current_hook, invoke):
    pats = "\n".join(f"- {k}: {PATTERNS[k]}" for k in prof["patterns"])
    prompt = f"""You write the first line of YouTube Shorts.
Topic: {topic}
Facts: {facts[:1500]}
Current weak opening: "{current_hook}"
Style: {prof['style']}
Channel rules: {prof['rules']}

Write ONE hook per pattern. Max {MAX_HOOK_WORDS - 2} words each, in the SAME language and
script as the current opening. It must make the viewer need the answer. Truthful, no
invented facts. No greetings, no "did you know".
{pats}
Score each 1-10 (curiosity + specificity + clarity in 3 seconds, averaged).
Return JSON only: [{{"pattern": str, "hook": str, "score": number}}]"""
    hooks = [h for h in _json(_text(invoke(prompt))) if _clean_hook(h.get("hook", ""), prof)]
    return max(hooks, key=lambda h: float(h.get("score", 0))) if hooks else None


def _rewrite(prof, script, hook, invoke):
    n = len(script.split())
    closing = _sentences(script)[-1]
    prompt = f"""Rewrite this YouTube Short script to hold viewers past the first 10 seconds.
Style: {prof['style']}
Channel rules: {prof['rules']}

RULES:
- The FIRST sentence must be exactly: {hook}
- Next 1-2 sentences (seconds 3-10): say why it matters and open a loop. Tease what is
  coming, do NOT answer the hook yet. No introductions, no channel name.
- Then keep the original facts in the same order, but make each sentence short and spoken.
  Every 2nd sentence should add a new fact or twist so there is something new every few seconds.
- The LAST sentence must stay exactly: {closing}
- Keep the same language and script as the original. Do not add facts that are not in the original.
- Total length about {n} words (between {int(n * 0.9)} and {int(n * 1.08)}).
- Plain spoken text only. No labels, symbols, hashtags, stage directions.

ORIGINAL SCRIPT:
{script}

Return ONLY the new script text."""
    return _text(invoke(prompt))


def _valid(new, old, hook, prof):
    if not new or re.search(r"[#*\[\]{}]|^(hook|cta)\s*:", new, re.I | re.M):
        return False
    sents = _sentences(new)
    if len(sents) < 4:
        return False
    if _norm(sents[0]) != _norm(hook):
        return False
    if _norm(sents[-1]) != _norm(_sentences(old)[-1]):
        return False
    n_old, n_new = len(old.split()), len(new.split())
    if not (0.88 * n_old <= n_new <= 1.10 * n_old):
        return False
    low = new.lower()
    return not any(b in low for b in prof["banned"])


def polish_script(channel, script, topic, facts, invoke):
    """Return an upgraded script, or the original script if anything goes wrong."""
    try:
        if not _enabled(channel) or channel not in PROFILES:
            return script
        sents = _sentences(script)
        if len(sents) < 4:
            return script
        prof = PROFILES[channel]
        best = _pick_hook(prof, topic or "", facts or "", sents[0], invoke)
        if not best:
            print("RETENTION_LOG " + json.dumps({"channel": channel, "status": "no_hook"}))
            return script
        new = _rewrite(prof, script, best["hook"].strip(), invoke)
        if not _valid(new, script, best["hook"].strip(), prof):
            print("RETENTION_LOG " + json.dumps({"channel": channel, "status": "rejected"}))
            return script
        print("RETENTION_LOG " + json.dumps(
            {"channel": channel, "status": "applied", "pattern": best.get("pattern"),
             "score": best.get("score"), "hook": best["hook"].strip(),
             "words_before": len(script.split()), "words_after": len(new.split())},
            ensure_ascii=False))
        return new
    except Exception as e:  # never block a video run
        print(f"Retention polish skipped: {e}")
        return script
