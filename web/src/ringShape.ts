// The shape of the refresh ring: a chord diagram in a 100 x 100 box. Each source and each
// page gets an arc on the rim, as long as its number of links, and a ribbon joins every
// source to every page it feeds. Pure geometry, so the two sizes on screen share it.

interface Linked {
  id: string;
  feeds: string[];
}

export interface RingArc {
  key: string;
  source: string | null; // null for a page
  d: string;
}

export interface RingRibbon {
  key: string;
  source: string;
  d: string;
}

const RIM = 46; // radius of the arcs
const INNER = 42; // where the ribbons start
const GAP = 0.55; // space between arcs, measured in links

const point = (r: number, angle: number) =>
  `${(50 + r * Math.cos(angle)).toFixed(2)} ${(50 + r * Math.sin(angle)).toFixed(2)}`;

export function ringShape(sources: Linked[], pages: string[]): { arcs: RingArc[]; ribbons: RingRibbon[] } {
  const feeds = sources.map((s) => pages.map((_, p) => p).filter((p) => s.feeds.includes(pages[p])));
  const incoming = pages.map((_, p) => feeds.filter((f) => f.includes(p)).length);
  const links = feeds.reduce((n, f) => n + f.length, 0);
  if (links === 0) return { arcs: [], ribbons: [] };

  // Every link is drawn twice, once at its source and once at its page.
  const link = (2 * Math.PI) / (2 * links + GAP * (sources.length + pages.length));
  const gap = GAP * link;
  let angle = Math.PI - (links * link + gap * (sources.length - 1)) / 2; // sources centered on the left
  const place = (size: number) => {
    const start = angle;
    angle += size * link + gap;
    return start;
  };
  const sourceStart = feeds.map((f) => place(f.length));
  const pageStart = incoming.map(place);

  const arc = (start: number, size: number) => {
    const end = start + size * link;
    return `M${point(RIM, start)}A${RIM} ${RIM} 0 ${end - start > Math.PI ? 1 : 0} 1 ${point(RIM, end)}`;
  };
  const arcs: RingArc[] = [
    ...sources.map((s, i) => ({ key: s.id, source: s.id, d: arc(sourceStart[i], feeds[i].length) })),
    ...pages.map((name, p) => ({ key: name, source: null, d: arc(pageStart[p], incoming[p]) })),
  ];

  const used = pages.map(() => 0);
  const ribbons = sources.flatMap((s, i) =>
    [...feeds[i]].reverse().map((p, k) => {
      const a = sourceStart[i] + k * link;
      const b = pageStart[p] + (incoming[p] - 1 - used[p]++) * link;
      const edge = (from: number) => `A${INNER} ${INNER} 0 0 1 ${point(INNER, from + link)}Q50 50`;
      return {
        key: `${s.id}-${pages[p]}`,
        source: s.id,
        d: `M${point(INNER, a)}${edge(a)} ${point(INNER, b)}${edge(b)} ${point(INNER, a)}Z`,
      };
    }),
  );
  return { arcs, ribbons };
}
