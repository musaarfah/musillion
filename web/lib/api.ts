// The backend (FastAPI, ../backend) owns the game. The browser calls it through the /api/* proxy in
// next.config.ts, so the player cookie stays first-party; server components call it directly.
export const BACKEND_URL = process.env.BACKEND_URL ?? 'http://localhost:8010';

export type Outcome = 'correct' | 'wrong' | 'timeout';
export type Past = { points: number; status: Outcome };

export type PlayState =
  | { done: true; total: number; history: Past[] }
  | {
      done: false;
      total: number;
      position: number;
      prompt: string;
      secondsLeft: number;
      suggestion: string | null; // a "did you mean" still waiting for Haan/Nahi
      history: Past[];
    };

export type AnswerInput = { answer?: string; confirm?: boolean };

export type AnswerResult =
  | { status: 'maybe'; suggestion: string }
  | { status: Outcome; points: number; name: string | null };

export type ResultRow = { prompt: string; answer: string | null; name: string | null; points: number; status: Outcome };

/** Server-side: this browser's finished play, or null if it hasn't finished the live set. */
export async function fetchResults(playerCookie: string | undefined): Promise<ResultRow[] | null> {
  if (!playerCookie) return null;
  const res = await fetch(`${BACKEND_URL}/api/play/results`, {
    headers: { cookie: `mid=${playerCookie}` },
    cache: 'no-store',
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`results: ${res.status}`);
  return res.json();
}
