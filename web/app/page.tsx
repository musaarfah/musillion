import Image from 'next/image';
import Link from 'next/link';
import { copy } from '@/config/copy';
import truckArt from '@/public/truck-art.jpg';
import styles from './page.module.css';

export default function Home() {
  return (
    <main className="screen no-pattern">
      <Image src={truckArt} alt="" fill priority sizes="100vw" className={styles.backdrop} />
      <div className={styles.vignette} />
      <div className={styles.content}>
        <div className="tape" />
        <div className="scallop" />
        <div className={styles.hero}>
          <h1 className={styles.logo}>MUSILLION</h1>
          <p className={styles.tagline}>{copy.tagline}</p>
          <Link href="/play" className={styles.khelo}>
            {copy.play}
          </Link>
        </div>
        <p className={styles.credit}>{copy.photoCredit}</p>
        <div className="scallop up" />
        <div className="tape" />
      </div>
    </main>
  );
}
