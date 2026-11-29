import { useEffect } from 'react';
import type { CSSProperties } from 'react';

const TONES = [
  'var(--poly-1)',
  'var(--poly-2)',
  'var(--poly-3)',
  'var(--poly-4)',
  'var(--poly-5)',
] as const;

interface Fragment {
  points: string;
  tone: number;
  dx: number;
  dy: number;
  dr: number;
}

/** Fitted lattice on the left; scatter offsets pull each polygon loose until it settles. */
const FRAGMENTS: Fragment[] = [
  { points: '48,250 236,232 126,84', tone: 0, dx: -58, dy: 42, dr: 9 },
  { points: '328,250 516,232 470,84 372,64', tone: 1, dx: 64, dy: -46, dr: -8 },
  { points: '608,250 796,232 762,84 700,66 642,92', tone: 2, dx: -44, dy: 52, dr: 11 },
  { points: '48,364 236,364 142,512', tone: 3, dx: 52, dy: -38, dr: -10 },
  { points: '328,530 516,512 540,364 352,364', tone: 4, dx: -62, dy: 34, dr: 7 },
  { points: '608,640 796,640 702,512', tone: 0, dx: 46, dy: 48, dr: -9 },
  { points: '48,810 236,792 210,644 84,620', tone: 1, dx: -36, dy: -50, dr: 10 },
  { points: '328,810 516,792 540,644 420,620 340,660', tone: 2, dx: 58, dy: 40, dr: -7 },
  { points: '608,810 796,792 686,644', tone: 3, dx: -48, dy: -44, dr: 8 },
];

const CLUSTER = [
  { points: '140,60 420,10 360,240', tone: 0 },
  { points: '420,10 600,130 360,240', tone: 1 },
  { points: '600,130 730,300 520,330 360,240', tone: 2 },
  { points: '730,300 760,620 520,330', tone: 3 },
  { points: '360,240 520,330 430,470', tone: 1 },
  { points: '520,330 760,620 620,560 430,470', tone: 4 },
  { points: '430,470 620,560 330,700', tone: 0 },
  { points: '620,560 760,620 700,720 560,700', tone: 2 },
  { points: '90,330 360,240 210,560', tone: 4 },
  { points: '360,240 430,470 210,560', tone: 2 },
  { points: '210,560 430,470 330,700', tone: 1 },
  { points: '20,150 140,60 90,330 0,310', tone: 3 },
];

const OUTLINES = [
  { points: '70,470 250,410 190,610', tone: '--spectrum-4', opacity: 0.5 },
  { points: '470,80 620,40 570,190', tone: '--spectrum-4', opacity: 0.5 },
  { points: '250,140 470,110 500,240 420,300', tone: '--spectrum-2', opacity: 0.55 },
  { points: '590,380 750,350 730,500 650,540', tone: '--spectrum-2', opacity: 0.55 },
  { points: '120,120 260,70 220,220', tone: '--spectrum-5', opacity: 0.45 },
  { points: '330,560 470,610 380,710', tone: '--spectrum-5', opacity: 0.45 },
] as const;

/** One page-wide polygon field: a settled lattice on the right, fragments that fit into place on scroll. */
export function PolygonField() {
  return (
    <div
      aria-hidden
      className="poly-field pointer-events-none fixed inset-x-0 bottom-0 top-16 hidden md:block"
    >
      <svg
        viewBox="0 0 1440 900"
        preserveAspectRatio="xMidYMid slice"
        fill="none"
        className="poly-field-art absolute inset-0 h-full w-full"
      >
        {FRAGMENTS.map((item, index) => (
          <g
            key={item.points}
            className="shard-fit"
            style={
              {
                '--dx': item.dx,
                '--dy': item.dy,
                '--dr': item.dr,
              } as CSSProperties
            }
          >
            <polygon
              className={`shard-drift shard-drift--${index % 3}`}
              points={item.points}
              fill={TONES[item.tone]}
              fillOpacity="0.5"
              stroke="var(--poly-stroke)"
              strokeWidth="0.7"
            />
          </g>
        ))}

        <g className="cluster-flow">
          <g transform="translate(620 30)">
          <g className="mesh-drift-a">
            {CLUSTER.slice(0, 4).map((item) => (
              <polygon
                key={item.points}
                points={item.points}
                fill={TONES[item.tone]}
                stroke="var(--poly-stroke)"
              />
            ))}
          </g>
          <g className="mesh-drift-b">
            {CLUSTER.slice(4, 8).map((item) => (
              <polygon
                key={item.points}
                points={item.points}
                fill={TONES[item.tone]}
                stroke="var(--poly-stroke)"
              />
            ))}
          </g>
          <g className="mesh-drift-c">
            {CLUSTER.slice(8).map((item) => (
              <polygon
                key={item.points}
                points={item.points}
                fill={TONES[item.tone]}
                stroke="var(--poly-stroke)"
              />
            ))}
          </g>
          {OUTLINES.map((item, index) => (
            <g
              key={item.points}
              className={index < 2 ? 'mesh-drift-b' : index < 4 ? 'mesh-drift-a' : 'mesh-drift-c'}
              stroke={`var(${item.tone})`}
              strokeOpacity={item.opacity}
            >
              <polygon className="mesh-outline" points={item.points} />
            </g>
          ))}
        </g>
        </g>
      </svg>
    </div>
  );
}

/** Feeds reading progress into the fit factor: 0 = loose fragments, 1 = settled lattice. */
export function useFragmentFit() {
  useEffect(() => {
    const scroller = document.querySelector('main');
    if (!scroller) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    let raf = 0;
    let target = 0;
    let current = 0;
    let animating = false;

    const tick = () => {
      raf = 0;
      current += (target - current) * 0.12;
      if (Math.abs(target - current) < 0.001) current = target;
      scroller.style.setProperty('--fit', current.toFixed(4));
      animating = Math.abs(target - current) > 0.001;
      if (animating) raf = requestAnimationFrame(tick);
    };

    const update = () => {
      const max = scroller.scrollHeight - scroller.clientHeight;
      const progress = max > 0 ? Math.min(1, Math.max(0, scroller.scrollTop / max)) : 0;
      target = Math.min(1, progress * 1.15);
      if (!raf) {
        animating = true;
        raf = requestAnimationFrame(tick);
      }
    };
    const onScroll = () => {
      if (!raf) update();
    };

    update();
    scroller.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => {
      scroller.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      if (raf) cancelAnimationFrame(raf);
      scroller.style.removeProperty('--fit');
    };
  }, []);
}