import os
import time
import requests
import asyncio
import pygame
import edge_tts
import speech_recognition as sr
from faster_whisper import WhisperModel
from openai import OpenAI

# ==========================================
# 1. KONFIGURATION
# ==========================================
from dotenv import load_dotenv
load_dotenv()

WAKE_WORD = "hallo"

# --- LM Studio (Priorität laut Vorgabe) ---
# LM Studio bietet einen OpenAI-kompatiblen Endpoint an auf Port 1234
USE_LM_STUDIO = os.getenv("USE_LM_STUDIO", "True").lower() == "true"
LM_STUDIO_URL = os.getenv("LM_STUDIO_URL", "http://127.0.0.1:1234/v1")
LM_STUDIO_MODEL = os.getenv("LM_STUDIO_MODEL", "google/gemma-4-26b-a4b")

# --- Ollama (Alternative) ---
OLLAMA_API_GENERATE = os.getenv("OLLAMA_API_GENERATE", "http://localhost:11434/api/generate")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")

# ==========================================
# 2. INITIALISIERUNG
# ==========================================
print("[System] Lade Whisper Modell (base)...")
# CPU Nutzung (temporärer Fallback), bis CUDA 12 Toolkit auf Windows installiert ist
model = WhisperModel("base", device="cpu", compute_type="int8")

print("[System] Initialisiere Sprachausgabe (edge-tts + pygame)...")
pygame.mixer.init()

EDGE_TTS_VOICE = "de-DE-KatjaNeural" # Sehr flüssige, natürliche Stimme

async def _save_audio(text, voice, filename):
    communicate = edge_tts.Communicate(text, voice)
    await communicate.save(filename)

def speak(text):
    print(f"[Agent]: {text}")
    audio_file = "response.mp3"
    
    # Sicherstellen, dass alte Datei freigegeben ist
    if pygame.mixer.music.get_busy():
        pygame.mixer.music.unload()
        
    # MP3 Datei generieren
    asyncio.run(_save_audio(text, EDGE_TTS_VOICE, audio_file))
    
    # Abspielen
    pygame.mixer.music.load(audio_file)
    pygame.mixer.music.play()
    
    # Warten bis fertig gespielt
    while pygame.mixer.music.get_busy():
        pygame.time.Clock().tick(10)
        
    # Direkt entladen für die nächste Aufnahme
    pygame.mixer.music.unload()

# ==========================================
# 3. LLM ANFRAGE
# ==========================================
def ask_llm(prompt):
    print("[System] Frage LLM an...")
    
    system_prompt = (
        "Du bist ein lokaler Desktop-Agent. "
        "Antworte kurz, klar und freundlich auf Deutsch. "
        "Maximal 2 Sätze."
    )

    if USE_LM_STUDIO:
        client = OpenAI(base_url=LM_STUDIO_URL, api_key="not-needed")
        try:
            response = client.chat.completions.create(
                model=LM_STUDIO_MODEL,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.7
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"[LM Studio Fehler] Konnte keine Verbindung herstellen: {e}"
    else:
        try:
            res = requests.post(OLLAMA_API_GENERATE, json={
                "model": OLLAMA_MODEL,
                "system": system_prompt,
                "prompt": prompt,
                "stream": False
            })
            if res.status_code == 200:
                return res.json().get("response", "").strip()
            else:
                return f"[Ollama Fehler] Status: {res.status_code}"
        except Exception as e:
            return f"[Ollama Fehler] Konnte keine Verbindung herstellen: {e}"

# ==========================================
# 4. HAUPTSCHLEIFE (LISTEN & STT)
# ==========================================
recognizer = sr.Recognizer()
# Erhöhe die erlaubte Sprechpause auf 2.5 Sekunden, damit er bei einem Atemzug nicht gleich abbricht.
recognizer.pause_threshold = 2.5 
microphone = sr.Microphone()

with microphone as source:
    print("[System] Passe Mikrofon an Umgebungsgeräusche an. Bitte kurz leise sein...")
    recognizer.adjust_for_ambient_noise(source, duration=2)

print("\n--- AGENT BEREIT ---")
speak("Ich bin online und höre zu.")

while True:
    try:
        with microphone as source:
            print("\n[Hört zu...]")
            # Hört solange, bis tatsächlich 2.5 Sekunden Stille eintreten (ohne starres Zeitlimit)
            audio = recognizer.listen(source)
        
        # Audio vorübergehend in wav speichern, da WhisperModel Dateien präferiert
        with open("temp.wav", "wb") as f:
            f.write(audio.get_wav_data())

        # STT mit Whisper durchführen
        segments, info = model.transcribe("temp.wav", beam_size=5, language="de")
        transcript = "".join([segment.text for segment in segments]).strip()
        
        if transcript:
            print(f"[Du]: {transcript}")
            
            # Wake-Word temporär deaktiviert, um freies Testen zu ermöglichen
            answer = ask_llm(transcript)
            speak(answer)
                
    except KeyboardInterrupt:
        print("\n[System] Agent manuell beendet.")
        break
    except Exception as e:
        print(f"[Fehler in Hauptschleife]: {e}")
