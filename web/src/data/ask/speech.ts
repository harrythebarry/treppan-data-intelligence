/**
 * Speaking a question and hearing the answer, on this device only. A browser may send a recording, or the words to be
 * read, to a service of its own: where it cannot say that it works on the device, the buttons are not shown. Nothing
 * is recorded here, and only the answer's spoken line is ever read aloud (it holds no figure).
 */
interface Heard {
  results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>;
}
interface Recogniser {
  lang: string;
  interimResults: boolean;
  processLocally?: boolean;
  onresult: ((e: Heard) => void) | null;
  onerror: ((e: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
interface RecogniserClass {
  new (): Recogniser;
  available?: (o: { langs: string[]; processLocally: boolean }) => Promise<string>;
}

const LANG = 'en-GB';
const LANGS = [LANG, 'en-US'];

function recogniserClass(): RecogniserClass | undefined {
  const w = window as unknown as { SpeechRecognition?: RecogniserClass; webkitSpeechRecognition?: RecogniserClass };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
}

/** The language this browser can listen to without sending anything away, or null. */
export async function listensHere(): Promise<string | null> {
  const R = recogniserClass();
  if (!R?.available) return null;
  for (const lang of LANGS) {
    try {
      if ((await R.available({ langs: [lang], processLocally: true })) === 'available') return lang;
    } catch {
      return null;
    }
  }
  return null;
}

const WHY: Record<string, string> = {
  'not-allowed': 'The microphone is off for this page. Allow it in the browser, or type the question.',
  'no-speech': 'Nothing was heard. Try again, or type the question.',
  'audio-capture': 'No microphone was found. Type the question.',
};

/** Listens for one question. Returns a function that stops listening. */
export function listen(lang: string, on: { words: (words: string, done: boolean) => void; failed: (why: string) => void; end: () => void }): () => void {
  const R = recogniserClass();
  if (!R) {
    on.end();
    return () => undefined;
  }
  const r = new R();
  r.lang = lang;
  r.interimResults = true;
  r.processLocally = true;
  r.onresult = (e) => {
    const parts = Array.from(e.results);
    on.words(parts.map((p) => p[0]?.transcript ?? '').join(' ').trim(), parts.length > 0 && parts.every((p) => p.isFinal));
  };
  r.onerror = (e) => {
    if (e.error !== 'aborted') on.failed(WHY[e.error ?? ''] ?? 'That could not be heard. Try again, or type the question.');
  };
  r.onend = () => on.end();
  r.start();
  return () => r.abort();
}

function voiceHere(): SpeechSynthesisVoice | undefined {
  const voices = typeof window !== 'undefined' && 'speechSynthesis' in window ? window.speechSynthesis.getVoices() : [];
  const own = voices.filter((v) => v.localService && v.lang.toLowerCase().startsWith('en'));
  return own.find((v) => v.lang === LANG) ?? own[0];
}

export const speaksHere = (): boolean => !!voiceHere();

/** Calls back when the browser's voices arrive (they load late). Returns a function that stops waiting. */
export function onVoices(changed: () => void): () => void {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return () => undefined;
  const s = window.speechSynthesis;
  s.addEventListener?.('voiceschanged', changed);
  return () => s.removeEventListener?.('voiceschanged', changed);
}

/** Reads a spoken line aloud with a voice of this device. A line with a digit in it is never read. */
export function say(line: string): boolean {
  const voice = voiceHere();
  if (!voice || /\d/.test(line)) return false;
  hush();
  const u = new SpeechSynthesisUtterance(line);
  u.voice = voice;
  u.lang = voice.lang;
  window.speechSynthesis.speak(u);
  return true;
}

export function hush(): void {
  if (typeof window !== 'undefined' && 'speechSynthesis' in window) window.speechSynthesis.cancel();
}
