'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import { copy } from '@/config/copy';
import { edition } from '@/config/edition';
import type { AnswerInput, AnswerResult, PlayState } from '@/lib/api';
import { ProgressDots, ScorePopup, TimerRing } from './parts';
import s from './game.module.css';

type Open = Extract<PlayState, { done: false }>;
type Phase = 'loading' | 'ask' | 'maybe' | 'sending' | 'pop' | 'error';

const POP_MS = 1400;

async function fetchState(): Promise<PlayState> {
  const res = await fetch('/api/play', { method: 'POST' });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}

export function Game() {
  const router = useRouter();
  const [phase, setPhase] = useState<Phase>('loading');
  const [play, setPlay] = useState<Open | null>(null);
  const [draft, setDraft] = useState('');
  const [left, setLeft] = useState<number>(edition.secondsPerQuestion);
  const [suggestion, setSuggestion] = useState<string | null>(null);
  const [pop, setPop] = useState<{ points: number; note: string } | null>(null);
  const deadline = useRef(0);
  const sending = useRef(false);
  const input = useRef<HTMLInputElement>(null);

  const apply = useCallback(
    (state: PlayState) => {
      if (state.done) return router.replace('/natija');
      deadline.current = Date.now() + state.secondsLeft * 1000;
      setLeft(Math.ceil(state.secondsLeft));
      setPlay(state);
      setDraft('');
      setPop(null);
      setSuggestion(state.suggestion);
      setPhase(state.suggestion ? 'maybe' : 'ask');
    },
    [router],
  );

  // Ask the server where we are: the current question (with the time it has left) or done.
  const load = useCallback(
    () => fetchState().then(apply, () => setPhase('error')),
    [apply],
  );

  const send = useCallback(
    async (body: AnswerInput) => {
      if (sending.current) return;
      sending.current = true;
      setPhase('sending');
      try {
        const res = await fetch('/api/play/answer', {
          method: 'POST',
          headers: { 'content-type': 'application/json' },
          body: JSON.stringify(body),
        });
        if (res.status === 409) return void (await load()); // out of step (e.g. another tab): resync
        if (!res.ok) throw new Error(String(res.status));
        const result: AnswerResult = await res.json();
        if (result.status === 'maybe') {
          setSuggestion(result.suggestion);
          setPhase('maybe');
          return;
        }
        const note = result.status === 'correct' ? (result.name ?? '') : result.status === 'timeout' ? copy.timeout : copy.wrong;
        setPop({ points: result.points, note });
        setPhase('pop');
        setTimeout(load, POP_MS); // the next question is served (and its clock starts) after the popup
      } catch {
        setPhase('error');
      } finally {
        sending.current = false;
      }
    },
    [load],
  );

  useEffect(() => {
    fetchState().then(apply, () => setPhase('error'));
  }, [apply]);

  // The visible countdown. The server keeps the real clock; at zero we tell it, and it records a timeout.
  useEffect(() => {
    if (phase !== 'ask' && phase !== 'maybe') return;
    const id = setInterval(() => {
      const remaining = Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000));
      setLeft(remaining);
      if (remaining === 0) send({ answer: '' });
    }, 250);
    return () => clearInterval(id);
  }, [phase, send]);

  useEffect(() => {
    if (phase === 'ask') input.current?.focus();
  }, [phase, play?.position]);

  if (phase === 'error' || !play) {
    return (
      <main className="screen">
        <div className="tape" />
        <div className={s.center} aria-live="polite">
          {phase === 'error' ? (
            <>
              <p>{copy.error}</p>
              <button className={s.retry} onClick={() => { setPhase('loading'); load(); }}>
                {copy.retry}
              </button>
            </>
          ) : (
            <p>{copy.loading}</p>
          )}
        </div>
        <div className="tape" />
      </main>
    );
  }

  const locked = phase !== 'ask';
  return (
    <main className="screen">
      <div className="tape" />
      <header className={s.header}>
        <span className={s.counter}>{copy.question(play.position, play.total)}</span>
        <ProgressDots history={play.history} total={play.total} current={play.position} />
      </header>

      <section className={s.stage}>
        <TimerRing left={left} of={edition.secondsPerQuestion} />
        <h1 key={play.position} className={s.prompt}>
          {play.prompt}
        </h1>
      </section>

      <div className={s.bottom}>
        <div className={s.status} aria-live="polite">
          {phase === 'maybe' && suggestion ? (
            <div className={s.maybe}>
              <span className={s.maybeText}>{copy.didYouMean(suggestion)}</span>
              <button className={s.yes} onClick={() => send({ confirm: true })}>{copy.yes}</button>
              <button className={s.no} onClick={() => send({ confirm: false })}>{copy.no}</button>
            </div>
          ) : (
            play.position === 1 && phase === 'ask' && <span className={s.hint}>{copy.firstHint}</span>
          )}
        </div>
        <form
          className={s.form}
          onSubmit={(e) => {
            e.preventDefault();
            if (draft.trim()) send({ answer: draft });
          }}
        >
          <label htmlFor="answer" className="visually-hidden">{copy.answerLabel}</label>
          <input
            id="answer"
            ref={input}
            className={s.input}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={locked}
            placeholder={copy.placeholder}
            autoComplete="off"
            autoCapitalize="words"
            spellCheck={false}
            maxLength={120}
          />
          <button type="submit" className={s.send} disabled={locked} aria-label={copy.send}>
            <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#101b44" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M5 12h14M13 6l6 6-6 6" />
            </svg>
          </button>
        </form>
      </div>
      <div className="tape" />

      {phase === 'pop' && pop && <ScorePopup points={pop.points} note={pop.note} />}
    </main>
  );
}
