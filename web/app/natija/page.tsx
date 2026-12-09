import { Suspense } from 'react';
import Link from 'next/link';
import { redirect } from 'next/navigation';
import { copy } from '@/config/copy';
import { MAX_POINTS, tierFor } from '@/config/tiers';
import { cookies } from 'next/headers';
import { fetchResults } from '@/lib/api';
import { ShareButton } from './ShareButton';
import s from './natija.module.css';

export default function NatijaPage() {
  return (
    <main className="screen">
      <div className="tape" />
      <Suspense fallback={<p className={s.loading}>{copy.loading}</p>}>
        <Natija />
      </Suspense>
      <div className="tape" />
    </main>
  );
}

// Reads this browser's cookie and its play, so it renders per request inside the Suspense boundary.
async function Natija() {
  const rows = await fetchResults((await cookies()).get('mid')?.value);
  if (!rows) redirect('/play'); // not finished (or not started): back to the game

  const total = rows.reduce((t, r) => t + r.points, 0);
  const max = MAX_POINTS * rows.length;
  return (
    <>
      <div className={s.top}>
        <h1 className={s.heading}>{copy.shabash}</h1>
        <span className={s.sub}>{copy.todaysResult}</span>
      </div>

      <div className={s.total}>
        <div>
          <div className={s.label}>{copy.total}</div>
          <div className={s.score}>
            {total}
            <span className={s.max}> / {max}</span>
          </div>
        </div>
        <div className={s.squares} role="img" aria-label={rows.map((r) => r.points).join(', ')}>
          {rows.map((r, i) => (
            <span key={i} className={s.square} style={{ background: tierFor(r.points).color }} />
          ))}
        </div>
      </div>

      <ol className={s.rows}>
        {rows.map((r, i) => {
          const tier = tierFor(r.points);
          const shown = r.name ?? r.answer ?? (r.status === 'timeout' ? copy.timeout : copy.wrong);
          return (
            <li key={i} className={s.row}>
              <span className={s.num} style={{ background: tier.color, color: tier.ink }}>{i + 1}</span>
              <span className={s.text}>
                <span className={s.prompt}>{r.prompt}</span>
                <span className={`${s.answer} ${r.status === 'correct' ? '' : s.missed}`}>{shown}</span>
              </span>
              <span className={s.pill} style={{ background: tier.color, color: tier.ink }}>
                {tier.name} +{r.points}
              </span>
            </li>
          );
        })}
      </ol>

      <div className={s.actions}>
        <ShareButton total={total} max={max} />
        <Link href="/" className={s.home}>{copy.home}</Link>
      </div>
    </>
  );
}
