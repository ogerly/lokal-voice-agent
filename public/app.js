document.addEventListener('DOMContentLoaded', () => {
    const initBtn = document.getElementById('init-btn');
    const micBtn = document.getElementById('mic-btn');
    const statusText = document.getElementById('status-text');
    const aiCore = document.getElementById('ai-core');
    const chatLog = document.getElementById('chat-log');
    const audioPlayer = document.getElementById('audio-player');
    
    // Status visualizers
    const micDot = document.getElementById('mic-dot');
    const micStateText = document.getElementById('mic-state-text');
    
    let mediaRecorder = null;
    let audioChunks = [];
    let isContinuousMode = false;
    
    // VAD globals
    let audioContext = null;
    let analyser = null;
    let microphone = null;
    let vadInterval = null;
    let isSpeaking = false;
    let silenceStart = null;
    const SILENCE_THRESHOLD_MS = 2500; // 2.5 Sekunden Stille bedeuten "Satz beendet" (angepasst an CLI version)
    const VOLUME_THRESHOLD = 5; // Minimaler Ausschlag (0-255), um als Sprechen zu gelten

    // --- Helpers ---
    function addMessage(text, role) {
        if (!text) return;
        const div = document.createElement('div');
        div.className = `message ${role}`;
        div.textContent = text;
        chatLog.appendChild(div);
        chatLog.scrollTop = chatLog.scrollHeight;
    }

    function setVisualState(state, text) {
        aiCore.className = 'ai-core'; 
        if (state) aiCore.classList.add(state);
        statusText.textContent = text;
    }

    function setMicState(active) {
        if (active) {
            micDot.className = 'dot listening';
            micStateText.textContent = 'Mic Aktiv';
        } else {
            micDot.className = 'dot standby';
            micStateText.textContent = 'Mic Standby';
        }
    }

    async function playAudioResponse(base64Audio) {
        return new Promise((resolve) => {
            if (!base64Audio) {
                resolve();
                return;
            }
            const audioSrc = `data:audio/mp3;base64,${base64Audio}`;
            audioPlayer.src = audioSrc;
            
            audioPlayer.onplay = () => setVisualState('speaking', 'Mantis spricht...');
            
            audioPlayer.onended = () => {
                if (!isContinuousMode) setVisualState('', 'Bereit (Mikrofon Aus)');
                resolve();
            };
            audioPlayer.onerror = () => {
                if (!isContinuousMode) setVisualState('', 'Bereit (Mikrofon Aus)');
                resolve();
            };

            audioPlayer.play().catch(e => resolve());
        });
    }

    // --- Init Agent ---
    initBtn.addEventListener('click', async () => {
        initBtn.classList.add('hidden');
        setVisualState('', 'System_Boot...');
        
        try {
            const response = await fetch('/api/intro', { method: 'POST' });
            if (!response.ok) throw new Error('API Error');
            
            const data = await response.json();
            addMessage(data.text, 'agent');
            await playAudioResponse(data.audio_b64);
            
            setVisualState('', 'Bereit');
            micBtn.classList.remove('hidden');
            
        } catch (error) {
            console.error(error);
            addMessage('Backend unerreichbar.', 'error');
            setVisualState('', 'Fehler');
            initBtn.classList.remove('hidden');
        }
    });

    // --- Voice Activity Detection (VAD) & Continuous Loop ---
    let activeStream = null;

    async function startVADLoop() {
        if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
            alert('Kein Mikrofon-Zugriff im Browser!');
            return;
        }

        try {
            activeStream = await navigator.mediaDevices.getUserMedia({ audio: true });
        } catch (err) {
            alert('Mikrofon-Zugriff fehlgeschlagen.');
            isContinuousMode = false;
            return;
        }

        mediaRecorder = new MediaRecorder(activeStream, { mimeType: 'audio/webm' });
        
        audioContext = new (window.AudioContext || window.webkitAudioContext)();
        if (audioContext.state === 'suspended') {
            await audioContext.resume();
        }
        analyser = audioContext.createAnalyser();
        analyser.fftSize = 512;
        analyser.smoothingTimeConstant = 0.1;

        microphone = audioContext.createMediaStreamSource(activeStream);
        microphone.connect(analyser);

        const dataArray = new Uint8Array(analyser.frequencyBinCount);

        mediaRecorder.ondataavailable = e => {
            if (e.data.size > 0) audioChunks.push(e.data);
        };

        // Das passiert, wenn das VAD eine Pause erkennt und stop() ruft
        mediaRecorder.onstop = async () => {
            clearInterval(vadInterval);
            
            // WICHTIG: Das Mikrofon bleibt optisch an, da wir nur die Audioverarbeitung starten.
            // Der User soll sehen, dass das System durchgehend seinen Zustand hält.
            setVisualState('processing', 'Verarbeite Audio...');
            
            const audioBlob = new Blob(audioChunks, { type: 'audio/webm' });
            audioChunks = [];
            
            await sendAudioToServer(audioBlob);
            
            // Wenn der Modus noch aktiv ist, starte die nächste Aufnahme-Runde
            if (isContinuousMode) {
                startRecordingSession();
            } else {
                // Wirklich abräumen, wenn der Modus beendet wurde
                if (activeStream) {
                    activeStream.getTracks().forEach(track => track.stop());
                }
                if (audioContext && audioContext.state !== 'closed') {
                    audioContext.close();
                }
            }
        };

        const startRecordingSession = () => {
            if (!isContinuousMode) return;
            
            isSpeaking = false;
            silenceStart = null;
            audioChunks = [];
            
            setMicState(true);
            setVisualState('listening', 'Hört zu...');
            mediaRecorder.start();
            
            // Check Volume alle 100ms
            vadInterval = setInterval(() => {
                analyser.getByteFrequencyData(dataArray);
                let sum = 0;
                for(let i=0; i<dataArray.length; i++) sum += dataArray[i];
                let averageVolume = sum / dataArray.length;
                
                if (averageVolume > VOLUME_THRESHOLD) {
                    isSpeaking = true;
                    silenceStart = null; // Stille unterbrochen
                    setVisualState('listening', 'Nimmt auf...');
                } else {
                    if (isSpeaking) {
                        if (!silenceStart) silenceStart = Date.now();
                        // Wenn die Stille länger als der Threshold anhält -> Satz beendet!
                        if (Date.now() - silenceStart > SILENCE_THRESHOLD_MS) {
                            if (mediaRecorder.state === "recording") {
                                mediaRecorder.stop(); // Triggert onstop
                            }
                        }
                    }
                }
            }, 100);
        };

        // Initiale Runde starten
        startRecordingSession();
    }

    async function sendAudioToServer(blob) {
        const formData = new FormData();
        formData.append('audio', blob, 'recording.webm');

        try {
            const response = await fetch('/api/talk', { method: 'POST', body: formData });
            if (!response.ok) return;
            
            const data = await response.json();
            
            // Text im UI
            if (data.user_text && data.user_text.length > 2) addMessage(data.user_text, 'user');
            if (data.text) addMessage(data.text, 'agent');
            
            // Prüfen ob Agent uns befohlen hat, das Mikrofon auszuschalten
            if (data.mic_off) {
                disableContinuousMode();
            }
            
            // Audio abspielen (blockiert, bis es fertig ist)
            await playAudioResponse(data.audio_b64);
            
        } catch (error) {
            console.error(error);
        }
    }

    function disableContinuousMode() {
        isContinuousMode = false;
        micBtn.textContent = "Dauerhaftes Mikrofon aktivieren";
        micBtn.className = "btn secondary";
        setMicState(false);
        setVisualState('', 'Standby (Mikrofon Aus)');
        if (vadInterval) clearInterval(vadInterval);
        if (mediaRecorder && mediaRecorder.state === "recording") {
            // Leeren Stop ausführen, ohne nochmal zum Server zu senden
            mediaRecorder.onstop = null; 
            mediaRecorder.stop();
        }
        if (activeStream) {
            activeStream.getTracks().forEach(track => track.stop());
            activeStream = null;
        }
        if (audioContext && audioContext.state !== 'closed') {
            audioContext.close();
        }
    }

    // Toggle Continuous Recording
    micBtn.addEventListener('click', async () => {
        if (!isContinuousMode) {
            // Start Continuous Mode
            isContinuousMode = true;
            micBtn.textContent = "Dauerhaftes Mikrofon abschalten";
            micBtn.className = "btn recording";
            await startVADLoop();
        } else {
            // Stop Continuous Mode
            disableContinuousMode();
        }
    });
});
