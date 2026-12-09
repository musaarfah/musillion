'use client';

import { useState } from 'react';
import { copy } from '@/config/copy';
import s from './natija.module.css';

export function ShareButton({ total, max }: { total: number; max: number }) {
  const [copied, setCopied] = useState(false);
  async function share() {
    const text = copy.shareText(total, max);
    const url = window.location.origin;
    try {
      if (navigator.share) await navigator.share({ text, url });
      else {
        await navigator.clipboard.writeText(`${text} ${url}`);
        setCopied(true);
      }
    } catch {
      // the player closed the share sheet: nothing to do
    }
  }
  return (
    <button className={s.share} onClick={share}>
      {copied ? copy.shared : copy.share}
    </button>
  );
}
