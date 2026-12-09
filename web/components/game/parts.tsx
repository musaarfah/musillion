import { MAX_POINTS, tierFor } from '@/config/tiers';
import { copy } from '@/config/copy';
import type { Past } from '@/lib/api';
import s from './game.module.css';

export function ProgressDots({ history, total, current }: { history: Past[]; total: number; current: number }) {
  return (
    <div className={s.dots} aria-hidden="true">
      {Array.from({ length: total }, (_, i) => {
        const past = history[i];
        if (past) return <span key={i} className={s.dot} style={{ background: tierFor(past.points).color }} />;
        return <span key={i} className={`${s.dot} ${i + 1 === current ? s.dotCurrent : ''}`} />;
      })}
    </div>
  );
}

export function TimerRing({ left, of }: { left: number; of: number }) {
  const color = left <= 5 ? 'var(--pink)' : 'var(--yellow)';
  const deg = Math.round((left / of) * 360);
  return (
    <div
      className={s.ring}
      style={{ background: `conic-gradient(${color} ${deg}deg, var(--navy-line) 0)` }}
      role="timer"
      aria-label={copy.secondsLeft(left)}
    >
      <div className={s.ringFace} style={{ color }}>
        {left}
      </div>
    </div>
  );
}

export function ScorePopup({ points, note }: { points: number; note: string }) {
  const tier = tierFor(points);
  return (
    <div
      role="status"
      className={`${s.pop} ${points === MAX_POINTS ? s.foil : ''}`}
      style={{ background: tier.color, color: tier.ink }}
    >
      <div className={s.popTier}>{tier.name}</div>
      <div className={s.popPoints}>+{points}</div>
      {note && <div className={s.popNote}>{note}</div>}
    </div>
  );
}
