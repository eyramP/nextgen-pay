const SETTING = "payment-sound";

let audio: AudioContext | undefined;
let on: boolean | undefined;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listener) => listener());

export function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** Off until someone turns it on. Remembered on this device. */
export function soundIsOn(): boolean {
  if (on === undefined) {
    try {
      on = localStorage.getItem(SETTING) === "on";
    } catch {
      on = false; // storage is blocked
    }
  }
  return on;
}

export function turnSound(next: boolean): void {
  on = next;
  try {
    localStorage.setItem(SETTING, next ? "on" : "off");
  } catch {
    // Storage is blocked, so the choice lasts until the page closes
  }
  tell();
}

export const soundIsAllowed = () => audio?.state === "running";

/** Browsers only allow sound after a tap or key press, so call this from one */
export async function allowSound(): Promise<void> {
  if (!audio) {
    audio = new AudioContext();
    // Phones also stop the sound by themselves, after a lock or a call
    audio.addEventListener("statechange", tell);
  }
  await audio.resume();
}

/** Two short rising notes, when the sound is on */
export function chime(): void {
  if (!soundIsOn() || !audio || !soundIsAllowed()) return;
  for (const [i, pitch] of [660, 990].entries()) {
    const start = audio.currentTime + i * 0.14;
    const note = audio.createOscillator();
    const volume = audio.createGain();
    note.frequency.value = pitch;
    volume.gain.setValueAtTime(0.25, start);
    volume.gain.exponentialRampToValueAtTime(0.001, start + 0.3);
    note.connect(volume).connect(audio.destination);
    note.start(start);
    note.stop(start + 0.3);
  }
}
