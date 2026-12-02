/* Shared voice helpers: push-to-talk recording (sent to OpenAI Whisper via
 * /api/transcribe) and a free browser-native wake-word listener (Web Speech
 * API) used by the Argus page. Both are optional progressive enhancements
 * -- pages using this must handle the "not supported" case in the UI.
 */

/** Records mic audio until stop() is called (or `maxMs` elapses), then
 * uploads it to /api/transcribe and resolves with the transcribed text.
 * Returns a controller: { stop(): Promise<string>, cancel(): void } */
async function startRecording(maxMs = 12000) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const chunks = [];
  const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
  const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);

  recorder.addEventListener('dataavailable', (e) => {
    if (e.data && e.data.size > 0) chunks.push(e.data);
  });

  let resolveStop;
  const stopped = new Promise((resolve) => { resolveStop = resolve; });

  recorder.addEventListener('stop', () => {
    stream.getTracks().forEach((t) => t.stop());
    resolveStop(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }));
  });

  recorder.start();
  const timer = setTimeout(() => {
    if (recorder.state !== 'inactive') recorder.stop();
  }, maxMs);

  return {
    async stop() {
      clearTimeout(timer);
      if (recorder.state !== 'inactive') recorder.stop();
      const blob = await stopped;
      if (blob.size === 0) return '';
      const form = new FormData();
      form.append('audio', blob, 'speech.webm');
      const res = await fetch('/api/transcribe', { method: 'POST', body: form });
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      return data.text || '';
    },
    cancel() {
      clearTimeout(timer);
      if (recorder.state !== 'inactive') recorder.stop();
      stream.getTracks().forEach((t) => t.stop());
    },
  };
}

/** Speaks text aloud via the browser's SpeechSynthesis API, if available.
 * No-op (resolves immediately) if unsupported. */
function speak(text) {
  return new Promise((resolve) => {
    if (!('speechSynthesis' in window) || !text) {
      resolve();
      return;
    }
    window.speechSynthesis.cancel(); // don't stack overlapping utterances
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.0;
    utter.onend = resolve;
    utter.onerror = resolve;
    window.speechSynthesis.speak(utter);
  });
}

/** Continuous wake-word spotter using Whisper via /api/transcribe.
 * Records overlapping chunks and checks each transcript for the trigger phrase.
 * Works in any browser that supports MediaRecorder (Chrome, Firefox, Safari, Edge).
 *
 * onWake(matchedText) is called once the phrase is heard; the caller is
 * responsible for stopping/restarting listening around that (see argus.html).
 */
class WakeWordListener {
  constructor(phrase, onWake, onStatus, chunkMs = 3000) {
    this.phrase = phrase.toLowerCase().trim();
    this.onWake = onWake;
    this.onStatus = onStatus || (() => {});
    this.chunkMs = chunkMs;
    this.active = false;
    this._stream = null;
  }

  // Whisper upload requires only MediaRecorder, which is a W3C standard.
  static isSupported() {
    return typeof MediaRecorder !== 'undefined';
  }

  async start() {
    if (!WakeWordListener.isSupported()) {
      this.onStatus('unsupported');
      return;
    }
    try {
      this._stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      this.onStatus('error', e.message);
      return;
    }
    this.active = true;
    this.onStatus('listening');
    this._poll();
  }

  async _poll() {
    while (this.active) {
      try {
        const transcript = await this._recordChunk();
        if (!this.active) break;
        if (transcript && transcript.toLowerCase().includes(this.phrase)) {
          // Release mic so the command recording can acquire it cleanly.
          this._releaseMic();
          this.onWake(transcript);
          return; // caller calls resume() when ready for next wake
        }
      } catch (e) {
        if (this.active) this.onStatus('error', e.message);
      }
    }
  }

  /** Re-acquire mic and resume polling after a wake event. */
  async resume() {
    if (!this.active) return;
    try {
      this._stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      this.onStatus('error', e.message);
      return;
    }
    this.onStatus('listening');
    this._poll();
  }

  _releaseMic() {
    if (this._stream) {
      this._stream.getTracks().forEach((t) => t.stop());
      this._stream = null;
    }
  }

  _recordChunk() {
    return new Promise((resolve, reject) => {
      const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
      const recorder = mimeType
        ? new MediaRecorder(this._stream, { mimeType })
        : new MediaRecorder(this._stream);
      const chunks = [];

      recorder.addEventListener('dataavailable', (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data);
      });

      recorder.addEventListener('stop', async () => {
        const blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size === 0) { resolve(''); return; }
        try {
          const form = new FormData();
          form.append('audio', blob, 'wake.webm');
          const res = await fetch('/api/transcribe', { method: 'POST', body: form });
          const data = await res.json();
          resolve(data.text || '');
        } catch (e) { reject(e); }
      });

      recorder.start();
      setTimeout(() => {
        if (recorder.state !== 'inactive') recorder.stop();
      }, this.chunkMs);
    });
  }

  stop() {
    this.active = false;
    this._releaseMic();
    this.onStatus('stopped');
  }
}
