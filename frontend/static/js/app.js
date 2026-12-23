/**
 * BRUNO — Frontend v2
 * Audio-reactive orb, streaming text, barge-in
 */

class BrunoApp {
    constructor() {
        // DOM - with null checks
        this.chatArea      = document.getElementById('chatArea');
        this.chatInput     = document.getElementById('chatInput');
        this.sendBtn       = document.getElementById('sendBtn');
        this.micBtn        = document.getElementById('micBtn');
        this.clearBtn      = document.getElementById('clearBtn');
        this.statusDot     = document.getElementById('statusDot');
        this.statusLabel   = document.getElementById('statusLabel');
        this.welcome       = document.getElementById('welcome');
        this.voiceOverlay  = document.getElementById('voiceOverlay');
        this.voiceClose    = document.getElementById('voiceClose');
        this.orbWrap       = document.getElementById('orbWrap');
        this.orbCore       = document.getElementById('orbCore');
        this.voiceText     = document.getElementById('voiceText');
        this.voiceSub      = document.getElementById('voiceSub');

        // State
        this.ws = null;
        this.voiceMode = false;
        this.listening = false;
        this.speaking = false;
        this.streaming = false;
        this.recognition = null;
        this.synth = window.speechSynthesis;
        this.currentUtt = null;

        // Audio analyser
        this.audioCtx = null;
        this.analyser = null;
        this.micStream = null;
        this.animFrame = null;

        this.init();
    }

    init() {
        this.connectWS();
        this.bindEvents();
        this.setupRecognition();
    }

    // ═══════════════════════════════
    // WEBSOCKET
    // ═══════════════════════════════

    connectWS() {
        const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
        this.ws = new WebSocket(`${proto}//${location.host}/ws/chat`);

        this.ws.onopen = () => {
            this.setStatus('Ready', true);
            console.log('WebSocket connected');
        };

        this.ws.onmessage = (e) => {
            const msg = JSON.parse(e.data);
            if (msg.type === 'state') {
                if (msg.state === 'thinking') {
                    this.showThinking();
                    this.setOrbState('thinking');
                } else if (msg.state === 'idle') {
                    this.setOrbState('idle');
                }
            } else if (msg.type === 'response') {
                this.hideThinking();
                this.handleResponse(msg.text, msg.elapsed);
            }
        };

        this.ws.onclose = () => {
            this.setStatus('Disconnected', false);
            console.log('WebSocket closed, reconnecting...');
            setTimeout(() => this.connectWS(), 3000);
        };

        this.ws.onerror = (e) => {
            this.setStatus('Error', false);
            console.error('WebSocket error:', e);
        };
    }

    setStatus(text, ok) {
        if (this.statusLabel) {
            this.statusLabel.textContent = text;
        }
        if (this.statusDot) {
            this.statusDot.className = 'status-dot' + (ok ? ' ok' : (ok === false ? ' err' : ''));
        }
    }

    // ═══════════════════════════════
    // EVENTS
    // ═══════════════════════════════

    bindEvents() {
        if (this.chatInput) {
            this.chatInput.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    this.send();
                }
            });
        }
        
        if (this.sendBtn) {
            this.sendBtn.addEventListener('click', () => this.send());
        }
        
        if (this.micBtn) {
            this.micBtn.addEventListener('click', () => this.toggleVoice());
        }
        
        if (this.clearBtn) {
            this.clearBtn.addEventListener('click', () => this.clearChat());
        }
        
        if (this.voiceClose) {
            this.voiceClose.addEventListener('click', () => this.toggleVoice());
        }
        
        if (this.orbWrap) {
            this.orbWrap.addEventListener('click', () => {
                if (this.speaking) this.stopSpeaking();
            });
        }
        
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && this.voiceMode) this.toggleVoice();
        });
    }

    // ═══════════════════════════════
    // SEND MESSAGE
    // ═══════════════════════════════

    send() {
        if (!this.chatInput) return;
        const text = this.chatInput.value.trim();
        if (!text || !this.ws || this.ws.readyState !== 1) return;

        if (this.speaking) this.stopSpeaking();
        this.streaming = false;

        this.hideWelcome();
        this.addMsg('user', text);
        this.chatInput.value = '';
        this.ws.send(JSON.stringify({ type: 'chat', text }));
    }

    handleResponse(text, elapsed) {
        if (this.voiceMode) {
            this.addMsgStreaming('bruno', text, elapsed, true);
        } else {
            this.addMsgStreaming('bruno', text, elapsed, false);
        }
    }

    // ═══════════════════════════════
    // MESSAGES
    // ═══════════════════════════════

    addMsg(role, text, elapsed = null) {
        this.hideWelcome();
        if (!this.chatArea) return;

        const row = document.createElement('div');
        row.className = `msg-row ${role}`;

        const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        const name = role === 'user' ? 'You' : 'Bruno';
        const initial = role === 'user' ? 'Y' : 'B';
        const timeStr = elapsed ? `${now} · ${elapsed}s` : now;

        row.innerHTML = `
            <div class="msg-header">
                <div class="msg-avatar">${initial}</div>
                <span class="msg-name">${name}</span>
                <span class="msg-time">${timeStr}</span>
            </div>
            <div class="msg-text">${this.escapeHtml(text)}</div>
        `;

        this.chatArea.appendChild(row);
        this.scroll();
    }

    async addMsgStreaming(role, text, elapsed, withTTS) {
        this.hideWelcome();
        if (!this.chatArea) return;
        
        this.streaming = true;

        const row = document.createElement('div');
        row.className = `msg-row ${role}`;

        const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        const timeStr = elapsed ? `${now} · ${elapsed}s` : now;

        row.innerHTML = `
            <div class="msg-header">
                <div class="msg-avatar">B</div>
                <span class="msg-name">Bruno</span>
                <span class="msg-time">${timeStr}</span>
            </div>
            <div class="msg-text"></div>
        `;

        this.chatArea.appendChild(row);
        const target = row.querySelector('.msg-text');

        if (withTTS) {
            this.speak(text);
        }

        if (this.voiceMode && this.voiceText) {
            this.voiceText.textContent = '';
        }

        const words = text.split(' ');
        const baseDelay = words.length > 80 ? 25 : words.length > 30 ? 50 : 70;

        for (let i = 0; i < words.length; i++) {
            if (!this.streaming) break;

            const span = document.createElement('span');
            span.className = 'word';
            span.textContent = words[i] + ' ';
            target.appendChild(span);

            if (this.voiceMode && this.streaming && this.voiceText) {
                const start = Math.max(0, i - 14);
                this.voiceText.textContent = words.slice(start, i + 1).join(' ');
            }

            this.scroll();
            await this.delay(baseDelay);
        }

        this.streaming = false;
    }

    showThinking() {
        if (!this.chatArea) return;
        if (document.getElementById('thinkingEl')) return;
        
        const div = document.createElement('div');
        div.id = 'thinkingEl';
        div.className = 'thinking-row';
        div.innerHTML = `
            <div class="msg-avatar" style="background:linear-gradient(135deg,var(--accent),var(--accent-2));color:#000;font-size:10px;font-weight:700;width:22px;height:22px;border-radius:6px;display:flex;align-items:center;justify-content:center;">B</div>
            <div class="thinking-dots"><span></span><span></span><span></span></div>
            <span class="thinking-label">Thinking...</span>
        `;
        this.chatArea.appendChild(div);
        this.scroll();
    }

    hideThinking() {
        const el = document.getElementById('thinkingEl');
        if (el) el.remove();
    }

    hideWelcome() {
        if (this.welcome) this.welcome.style.display = 'none';
    }

    clearChat() {
        if (!this.chatArea) return;
        this.chatArea.innerHTML = '';
        if (this.welcome) {
            this.welcome.style.display = 'flex';
            this.chatArea.appendChild(this.welcome);
        }
    }

    scroll() {
        if (this.chatArea) {
            requestAnimationFrame(() => {
                this.chatArea.scrollTop = this.chatArea.scrollHeight;
            });
        }
    }

    // ═══════════════════════════════
    // VOICE MODE
    // ═══════════════════════════════

    toggleVoice() {
        this.voiceMode = !this.voiceMode;

        if (this.voiceMode) {
            if (this.voiceOverlay) this.voiceOverlay.classList.add('active');
            if (this.micBtn) this.micBtn.classList.add('on');
            if (this.voiceText) this.voiceText.textContent = '';
            if (this.voiceSub) this.voiceSub.textContent = 'Listening...';
            this.setupAudio().then(() => this.startListening());
        } else {
            if (this.voiceOverlay) this.voiceOverlay.classList.remove('active');
            if (this.micBtn) this.micBtn.classList.remove('on');
            this.stopListening();
            this.stopSpeaking();
            this.teardownAudio();
        }
    }

    setOrbState(state) {
        if (!this.voiceOverlay) return;
        
        this.voiceOverlay.className = 'voice-overlay active';

        const map = {
            idle: 'orb-idle',
            listening: 'orb-listening',
            thinking: 'orb-thinking',
            speaking: 'orb-speaking',
        };

        if (map[state]) {
            this.voiceOverlay.classList.add(map[state]);
        }

        const subs = {
            idle: 'Tap orb or start speaking',
            listening: 'Listening...',
            thinking: 'Thinking...',
            speaking: 'Speaking... tap orb to stop',
        };
        
        if (this.voiceSub) {
            this.voiceSub.textContent = subs[state] || '';
        }
    }

    // ═══════════════════════════════
    // AUDIO ANALYSER
    // ═══════════════════════════════

    async setupAudio() {
        try {
            this.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            this.analyser = this.audioCtx.createAnalyser();
            this.analyser.fftSize = 256;
            this.analyser.smoothingTimeConstant = 0.8;

            this.micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const source = this.audioCtx.createMediaStreamSource(this.micStream);
            source.connect(this.analyser);

            this.animateOrb();
        } catch (e) {
            console.warn('Audio setup failed:', e);
        }
    }

    animateOrb() {
        if (!this.analyser || !this.voiceMode) return;

        const data = new Uint8Array(this.analyser.frequencyBinCount);
        this.analyser.getByteFrequencyData(data);

        const sum = data.reduce((a, b) => a + b, 0);
        const avg = sum / data.length;
        const level = Math.min(avg / 100, 1);

        const current = parseFloat(getComputedStyle(this.orbWrap).getPropertyValue('--level')) || 0;
        const smoothed = current * 0.6 + level * 0.4;

        if (this.orbWrap) {
            this.orbWrap.style.setProperty('--level', smoothed.toFixed(3));
        }

        this.animFrame = requestAnimationFrame(() => this.animateOrb());
    }

    teardownAudio() {
        if (this.animFrame) cancelAnimationFrame(this.animFrame);
        if (this.micStream) {
            this.micStream.getTracks().forEach(t => t.stop());
            this.micStream = null;
        }
        if (this.audioCtx) {
            this.audioCtx.close();
            this.audioCtx = null;
        }
        this.analyser = null;
    }

    // ═══════════════════════════════
    // SPEECH RECOGNITION
    // ═══════════════════════════════

    setupRecognition() {
        const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!SR) {
            console.warn('Speech recognition not supported');
            return;
        }

        this.recognition = new SR();
        this.recognition.continuous = true;
        this.recognition.interimResults = true;
        this.recognition.lang = 'en-US';

        this.recognition.onresult = (e) => {
            let interim = '';
            let final = '';
            for (let i = e.resultIndex; i < e.results.length; i++) {
                const t = e.results[i][0].transcript;
                if (e.results[i].isFinal) final += t;
                else interim += t;
            }

            if (this.voiceMode && this.voiceText) {
                this.voiceText.textContent = final || interim;
            }

            if (final) {
                this.handleVoiceInput(final.trim());
            }
        };

        this.recognition.onend = () => {
            this.listening = false;
            if (this.voiceMode && !this.speaking) {
                setTimeout(() => {
                    if (this.voiceMode && !this.speaking) this.startListening();
                }, 400);
            }
        };

        this.recognition.onerror = (e) => {
            console.warn('Recognition error:', e.error);
            this.listening = false;
            if (e.error === 'no-speech' || e.error === 'aborted') {
                if (this.voiceMode && !this.speaking) {
                    setTimeout(() => this.startListening(), 800);
                }
            }
        };
    }

    startListening() {
        if (!this.recognition) return;
        if (this.speaking) this.stopSpeaking();

        this.listening = true;
        this.setOrbState('listening');

        try { 
            this.recognition.start(); 
        } catch (e) { 
            console.warn('Recognition already running');
        }
    }

    stopListening() {
        if (this.recognition && this.listening) {
            try { this.recognition.stop(); } catch(e) {}
            this.listening = false;
        }
    }

    handleVoiceInput(text) {
        if (!text) return;

        if (this.speaking) {
            this.stopSpeaking();
            this.streaming = false;
        }

        this.hideWelcome();
        this.addMsg('user', text);
        if (this.voiceText) this.voiceText.textContent = '';
        this.setOrbState('thinking');

        if (this.ws && this.ws.readyState === 1) {
            this.ws.send(JSON.stringify({ type: 'chat', text }));
        }
    }

    // ═══════════════════════════════
    // TTS
    // ═══════════════════════════════

    speak(text) {
        if (!this.synth) return;

        this.synth.cancel();

        const clean = this.cleanForSpeech(text);
        if (!clean) return;

        this.stopListening();

        this.currentUtt = new SpeechSynthesisUtterance(clean);
        this.currentUtt.rate = 1.05;
        this.currentUtt.pitch = 1.0;
        this.currentUtt.volume = 1.0;

        const voices = this.synth.getVoices();
        const pick = voices.find(v => v.name.includes('Google') && v.lang.startsWith('en'))
            || voices.find(v => v.lang.startsWith('en') && v.localService)
            || voices.find(v => v.lang.startsWith('en'));
        if (pick) this.currentUtt.voice = pick;

        this.currentUtt.onstart = () => {
            this.speaking = true;
            this.setOrbState('speaking');
        };

        this.currentUtt.onend = () => {
            this.speaking = false;
            if (this.voiceMode) {
                this.setOrbState('listening');
                setTimeout(() => this.startListening(), 300);
            }
        };

        this.currentUtt.onerror = () => {
            this.speaking = false;
            if (this.voiceMode) {
                setTimeout(() => this.startListening(), 300);
            }
        };

        this.synth.speak(this.currentUtt);
    }

    stopSpeaking() {
        if (this.synth) this.synth.cancel();
        this.speaking = false;
        this.currentUtt = null;
        this.streaming = false;
    }

    cleanForSpeech(text) {
        return text
            .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}═─╔╗╚╝╠╣║│┌┐└┘├┤]/gu, '')
            .replace(/\*\*/g, '')
            .replace(/#{1,4}\s*/g, '')
            .replace(/```[\s\S]*?```/g, 'code block omitted')
            .replace(/`([^`]+)`/g, '$1')
            .replace(/https?:\/\/\S+/g, 'link')
            .replace(/\n{2,}/g, '. ')
            .replace(/\n/g, '. ')
            .replace(/\s{2,}/g, ' ')
            .trim();
    }

    // ═══════════════════════════════
    // UTILS
    // ═══════════════════════════════

    escapeHtml(s) {
        const d = document.createElement('div');
        d.textContent = s;
        return d.innerHTML;
    }

    delay(ms) {
        return new Promise(r => setTimeout(r, ms));
    }
}

// ═══ BOOT ═══
window.addEventListener('DOMContentLoaded', () => {
    window.bruno = new BrunoApp();
});

// Chrome voice loading
if (window.speechSynthesis) {
    window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices();
}