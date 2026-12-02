# agents_hindi/script_agent.py
from agents_hindi.model_invoke_agent_hindi import safe_invoke
from agents.script_utils import trim_to_sentences


def create_script(research_data, topic=None, comparison_insights=None):
    # Build competitor context if available
    competitor_context = ""
    if comparison_insights and not comparison_insights.get("error"):
        top_title    = comparison_insights.get("top_competitor_title", "")
        avg_views    = comparison_insights.get("competitor_avg_views", 0)
        avg_duration = comparison_insights.get("competitor_avg_duration_seconds", 0)
        recs         = comparison_insights.get("recommendations", [])
        competitor_context = f"""
COMPETITOR INTELLIGENCE (Hindi market ke liye):
- Is topic par sabse popular video: "{top_title}"
- Competitor average views: {avg_views:,}
- Ideal duration: {avg_duration}s — iske around rakho
- Suggestions: {'; '.join(recs[:2]) if recs else 'None'}
"""

    prompt = f"""
Ek YouTube Shorts script likho is research ke basis par.
Target duration: 30-40 seconds bolne mein (STRICT — 45 seconds se zyada nahi).
Target word count: EXACTLY 70 to 90 words. Yeh STRICT requirement hai — isse zyada ya kam mat likhna.
{competitor_context}

Rules:
- Pure Hindi mein likho (Hinglish allowed)
- Ekdum natural aur conversational tone
- Short punchy sentences. Max 10 words per sentence.
- Pehle 3 seconds mein shocking hook
- "Yaar suno...", "Sach mein?", "Aur suno...", "Bilkul sach hai..." jaisi expressions use karo
- 4-5 interesting facts batao topic ke baare mein (zyada detail mein)
- "Par yahan baat aur hai...", "Aur sabse mast part..." jaisi transitions use karo
- End mein CTA: "Follow karo aur aisi videos dekhte raho"
- Koi labels mat likho jaise "Hook:", "CTA:"
- Sirf bolne wale words likho, kuch aur nahi
- Script ekdum tight aur crisp rakho — 70-90 words se zyada mat jaana

Research: {research_data}

Example style (yeh example ~85 words ka hai, isi length ka target rakho):
Yaar suno, ye chemical reaction dekh ke tumhara dimaag ghoom jayega. Jab hydrogen peroxide aur potassium iodide milte hain, seconds mein itna foam nikalta hai ki poora table bhar jaata hai. Ise log "elephant toothpaste" bolte hain kyunki yeh bilkul asli toothpaste jaisa dikhta hai. Par yahan baat aur hai — is reaction mein itni garmi bhi paida hoti hai ki container garam ho jaata hai. Yeh oxygen gas itni fast release hoti hai ki foam upar ki taraf explode karta hai. Scientists ise catalytic decomposition kehte hain. Follow karo aur aisi videos dekhte raho.
"""

    response = safe_invoke(prompt)
    script = response.content.strip()

    # Enforce 70-90 word range — expand if too short, trim if too long
    for attempt in range(3):
        words = script.split()
        if len(words) >= 70:
            break
        print(f"Hindi script too short ({len(words)} words) — expanding, attempt {attempt+1}")
        prompt2 = (
            f"Yeh script sirf {len(words)} words ka hai. Isse EXACTLY 80 words tak expand karo.\n"
            f"Same hook, style, aur topic rakho. Aur 1 specific fact add karo.\n"
            f"Sirf expanded script return karo, koi labels ya explanation nahi.\n\n"
            f"Script to expand:\n{script}"
        )
        script = safe_invoke(prompt2).content.strip()
        print(f"Expansion attempt {attempt+1}: {len(script.split())} words")

    # Hard trim if over 95 words (would exceed ~40-45s at speaking pace)
    if len(script.split()) > 95:
        script = trim_to_sentences(script, 95, keep_last_sentence=True)
        print("Trimmed script to <=95 words on a sentence boundary")

    final_word_count = len(script.split())
    print(f"Final Hindi script: {final_word_count} words")

    try:
        from agents.retention_script import polish_script
        script = polish_script("hindi", script, topic or research_data[:80], research_data, safe_invoke)
    except Exception as e:
        print(f"Retention polish skipped: {e}")

    return script
