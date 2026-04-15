# Lokaler Voice Agent - Mantis

Mantis ist ein Web-basierter Voice-Agent, der auf rein lokalen Komponenten und Edge-APIs aufbaut. Er agiert als intelligentes Sprach-Assistenzsystem, das dich nahtlos über ein Browser-Frontend zuhört, antwortet und verarbeitet.

## Architektur
- **Voice Activity Detection (VAD):** Wird endlos und direkt im Browser (via `app.js` & `getUserMedia`) abgehandelt, um eine natürliche Sprechweise ohne manuelles "Knopfdrücken" zu ermöglichen.
- **Microservice (Flask):** Koordiniert die einzelnen Bausteine (`server.py`).
- **Speech-To-Text (STT):** Erfolgt lokal über `faster-whisper`.
- **Text-Generation (LLM):** Wird flexibel über `LM Studio` (kompatibel mit unzensierten/lokalen GGUF-Modellen) beigesteuert.
- **Text-To-Speech (TTS):** Generiert die fließende Sprachausgabe über die `edge-tts` Engine.

## Aufbau

Die Weboberfläche hält das Mikrofon dauerhaft offen und signalisiert dem Server per Upload, wenn ein Sprechblock (nach ca. 2,5s Stille) abgeschlossen ist. Der Server füttert das Transkript direkt in das Prompt und reicht die erzeugten Audiodaten zurück, woraufhin das System automatisch weiterlauscht. Mantis kann per einfachem Sprachbefehl (z.B. *"schalt dich ab"*) zurück in den Ruhezustand geschickt werden.
