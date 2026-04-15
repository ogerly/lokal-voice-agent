import os
import io
import json
import asyncio
import base64
import edge_tts
from flask import Flask, request, jsonify, send_from_directory
from faster_whisper import WhisperModel
from openai import OpenAI

app = Flask(__name__, static_folder='public')

# ==========================================
# 1. KONFIGURATION & INIT
# ==========================================
from dotenv import load_dotenv
load_dotenv()

USE_LM_STUDIO = os.getenv("USE_LM_STUDIO", "True").lower() == "true"
LM_STUDIO_URL = os.getenv("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")
LM_STUDIO_MODEL = os.getenv("LM_STUDIO_MODEL", "google/gemma-4-26b-a4b")
IDENTITY_FILE = "identity.md"

print("[System] Lade Whisper Modell (base)...")
model = WhisperModel("base", device="cpu", compute_type="int8")
print("[System] Verbinde zu LM Studio...")
client = OpenAI(base_url=LM_STUDIO_URL, api_key="not-needed")

# ==========================================
# 2. IDENTITY LOGIK
# ==========================================
def get_identity():
    if os.path.exists(IDENTITY_FILE):
        with open(IDENTITY_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            # Sehr simple Parsing Logik (Wir erwarten "voice=Katja" oder "voice=Conrad")
            if "voice=Conrad" in content:
                voice = "de-DE-ConradNeural"
                gender = "männlich"
            else:
                voice = "de-DE-KatjaNeural"
                gender = "weiblich"
            return {"exists": True, "voice": voice, "gender": gender}
    return {"exists": False, "voice": "de-DE-KatjaNeural", "gender": "unbekannt"}

def save_identity(gender_choice):
    if "männ" in gender_choice.lower() or "conrad" in gender_choice.lower() or "boy" in gender_choice.lower():
        voice = "voice=Conrad"
    else:
        voice = "voice=Katja" # Default
        
    with open(IDENTITY_FILE, "w", encoding="utf-8") as f:
        f.write("# Identity Configuration\n")
        f.write(f"name=Mantis\n")
        f.write(f"{voice}\n")

# ==========================================
# 3. LLM LOGIK (Persona Mantis)
# ==========================================
def ask_agent_mantis(user_text, is_intro=False):
    identity = get_identity()
    mic_off = False
    
    # 1. Ist das System noch im Setup?
    if not identity["exists"]:
        # Wenn wir schon Text haben, bedeutet das, er hat soeben geantwortet, was er mag
        if user_text:
            save_identity(user_text)
            final_identity = get_identity()
            system_prompt = f"""Du bist Mantis. Du hast gerade deine Setup-Phase beendet.
Deine Stimme ist nun {final_identity['gender']}.
Bedanke dich sehr kurz beim Nutzer für die Konfiguration und weise ihn darauf hin, dass er dich mit dem Befehl 'Schalte Mikrofon ab' oder 'Hör auf' jederzeit stummschalten kann. Frage danach, womit wir heute starten sollen."""
            
            messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_text}]
            
        # Keine Identität und kein Text = Erste Begrüßung
        else:
            system_prompt = """Du bist die KI 'Mantis'. Dein System wurde soeben das erste Mal hochgefahren. Deine Konfiguration fehlt noch.
Stelle dich extrem kurz als Mantis vor und frage den Nutzer, ob er eine MÄNNLICHE oder WEIBLICHE Stimme für dich bevorzugt."""
            messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": "Starte Onboarding."}]
            
    # 2. Regulärer Betrieb (Identität vorhanden)
    else:
        # Stop-Kommando erkennen (Einfacher Keyword-Matcher)
        text_lower = user_text.lower()
        if "mikrofon ab" in text_lower or "hör auf" in text_lower or "mikrofon aus" in text_lower or "abschalten" in text_lower or "schalt dich ab" in text_lower:
            mic_off = True
            
        system_prompt = f"""Du bist Mantis, eine professionelle, sehr smarte und direkte KI.
Deine Stimme ist {identity['gender']}. Antworte kurz, auf den Punkt und freundlich (maximal 3 Sätze)."""
        
        messages = [{"role": "system", "content": system_prompt}]
        
        if is_intro:
            messages.append({"role": "user", "content": "System hochgefahren. Erster Start des Tages. Begrüße mich kurz als Mantis mit deinem Namen und sage, dass du bereit bist. Erinnere mich extrem kurz daran, dass ich 'Mikrofon aus' sagen kann, um dich zu pausieren."})
        else:
            if mic_off:
                messages.append({"role": "user", "content": "Der Nutzer hat dich aufgefordert, das Mikrofon abzuschalten. Verabschiede dich extrem kurz in den Standby."})
            else:
                messages.append({"role": "user", "content": user_text})

    try:
        response = client.chat.completions.create(
            model=LM_STUDIO_MODEL,
            messages=messages,
            temperature=0.7
        )
        return {"text": response.choices[0].message.content.strip(), "mic_off": mic_off}
    except Exception as e:
        print("[Fehler LM Studio]:", e)
        return {"text": "Ich konnte leider keine Verbindung zum Mainframe herstellen.", "mic_off": False}

# ==========================================
# 4. AUDIO GENERIERUNG (TTS)
# ==========================================
async def generate_tts(text, voice):
    communicate = edge_tts.Communicate(text, voice)
    audio_data = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio_data += chunk["data"]
    return audio_data

# ==========================================
# 5. ENDPOINTS
# ==========================================
@app.route("/")
def index():
    return app.send_static_file('index.html')

@app.route("/<path:path>")
def static_files(path):
    return send_from_directory('public', path)

@app.route("/api/intro", methods=["POST"])
def intro():
    identity = get_identity() # Für die Stimmwahl
    
    # Mantis Setup oder Intro
    agent_response = ask_agent_mantis("", is_intro=True)
    
    identity_used = get_identity() # Erneut checken, falls Stimme soeben gesetzt
    audio_bytes = asyncio.run(generate_tts(agent_response["text"], identity_used["voice"]))
    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
    
    return jsonify({
        "text": agent_response["text"],
        "audio_b64": audio_b64,
        "mic_off": agent_response["mic_off"]
    })

@app.route("/api/talk", methods=["POST"])
def talk():
    if 'audio' not in request.files:
        return jsonify({"error": "No audio file provided"}), 400
        
    audio_file = request.files['audio']
    temp_path = "upload_temp.wav"
    audio_file.save(temp_path)
    
    # 1. STT mit Whisper
    segments, info = model.transcribe(temp_path, beam_size=5, language="de")
    user_text = "".join([segment.text for segment in segments]).strip()
    
    # 2. LLM
    if not user_text:
        # Wenn nur Stille hochgeschickt wurde, ignorieren
        return jsonify({"user_text": "", "text": "", "audio_b64": None, "mic_off": False})
        
    agent_response = ask_agent_mantis(user_text)
    
    # 3. TTS
    identity_used = get_identity()
    audio_bytes = asyncio.run(generate_tts(agent_response["text"], identity_used["voice"]))
    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')
    
    return jsonify({
        "user_text": user_text,
        "text": agent_response["text"],
        "audio_b64": audio_b64,
        "mic_off": agent_response["mic_off"]
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
