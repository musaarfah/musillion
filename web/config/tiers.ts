// The rarity tiers: the one place for their names, points, colours and how rare an answer must be.
// upTo = share of the answer pool, most famous first, that falls in this tier (0.3 = the most famous 30%).
export type Tier = { name: string; points: number; color: string; ink: string; upTo: number };

export const TIERS: Tier[] = [
  { name: 'Mamooli', points: 10, color: '#8f9e3a', ink: '#101b44', upTo: 0.3 }, // mehndi
  { name: 'Maroof', points: 30, color: '#ff7aa8', ink: '#101b44', upTo: 0.6 }, // gulabi
  { name: 'Nadir', points: 60, color: '#6b2fa3', ink: '#fff6e0', upTo: 0.8 }, // shahi jamni
  { name: 'Nayab', points: 85, color: '#c4122f', ink: '#fff6e0', upTo: 0.95 }, // laal joda
  { name: 'Yakta', points: 100, color: 'linear-gradient(120deg,#b8862b,#ffe08a 45%,#c9952f 70%,#ffe9a8)', ink: '#101b44', upTo: 1 }, // kundan
];

export const SIFAR: Tier = { name: 'Sifar', points: 0, color: '#56628f', ink: '#fff6e0', upTo: 0 };

export const MAX_POINTS = TIERS[TIERS.length - 1].points;

export function tierFor(points: number): Tier {
  return TIERS.find((t) => t.points === points) ?? SIFAR;
}
