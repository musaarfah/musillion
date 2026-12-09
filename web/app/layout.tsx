import type { Metadata, Viewport } from 'next';
import { Baloo_2, Lalezar } from 'next/font/google';
import { copy } from '@/config/copy';
import './globals.css';

const display = Lalezar({ variable: '--font-lalezar', weight: '400', subsets: ['latin'] });
const body = Baloo_2({ variable: '--font-baloo', weight: ['500', '700'], subsets: ['latin'] });

export const metadata: Metadata = {
  title: copy.title,
  description: `${copy.tagline}: Pakistan's pop-culture naming game.`,
};

export const viewport: Viewport = { themeColor: '#101b44' };

export default function RootLayout({ children }: LayoutProps<'/'>) {
  return (
    <html lang="en" className={`${display.variable} ${body.variable}`}>
      <body>{children}</body>
    </html>
  );
}
