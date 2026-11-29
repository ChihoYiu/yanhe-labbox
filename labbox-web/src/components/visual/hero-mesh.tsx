/**
 * Decorative "evidence lattice": interlocking translucent polygons drifting
 * behind the home hero. Purely visual — kept out of the accessibility tree.
 */
export function HeroMesh() {
  return (
    <div
      className="pointer-events-none absolute inset-0 overflow-hidden"
      aria-hidden
    >
      <div className="lab-grid absolute inset-0 opacity-30 [mask-image:linear-gradient(to_bottom,black,transparent_88%)]" />

      <div
        className="mesh-blob absolute right-[-12%] top-[-20%] h-[36rem] w-[36rem] rounded-full"
        style={{
          background:
            'radial-gradient(circle at 50% 50%, var(--aurora-1), transparent 62%)',
        }}
      />
      <div
        className="mesh-blob absolute bottom-[-24%] right-[14%] h-[28rem] w-[28rem] rounded-full"
        style={{
          background:
            'radial-gradient(circle at 50% 50%, var(--aurora-2), transparent 60%)',
          animationDelay: '-9s',
        }}
      />
      <div
        className="mesh-blob absolute left-[34%] top-[22%] h-[22rem] w-[22rem] rounded-full"
        style={{
          background:
            'radial-gradient(circle at 50% 50%, var(--aurora-3), transparent 60%)',
          animationDelay: '-15s',
        }}
      />

      <svg
        viewBox="0 0 760 720"
        fill="none"
        preserveAspectRatio="xMaxYMid slice"
        className="mesh-shard absolute right-0 top-1/2 hidden h-[114%] w-[64%] -translate-y-1/2 opacity-90 md:block"
      >
        <g className="mesh-drift-a">
          <polygon
            points="140,60 420,10 360,240"
            fill="var(--poly-1)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="420,10 600,130 360,240"
            fill="var(--poly-2)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="600,130 730,300 520,330 360,240"
            fill="var(--poly-3)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="730,300 760,620 520,330"
            fill="var(--poly-4)"
            stroke="var(--poly-stroke)"
          />
        </g>

        <g className="mesh-drift-b">
          <polygon
            points="360,240 520,330 430,470"
            fill="var(--poly-2)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="520,330 760,620 620,560 430,470"
            fill="var(--poly-5)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="430,470 620,560 330,700"
            fill="var(--poly-1)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="620,560 760,620 700,720 560,700"
            fill="var(--poly-3)"
            stroke="var(--poly-stroke)"
          />
        </g>

        <g className="mesh-drift-c">
          <polygon
            points="90,330 360,240 210,560"
            fill="var(--poly-5)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="360,240 430,470 210,560"
            fill="var(--poly-3)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="210,560 430,470 330,700"
            fill="var(--poly-2)"
            stroke="var(--poly-stroke)"
          />
          <polygon
            points="20,150 140,60 90,330 0,310"
            fill="var(--poly-4)"
            stroke="var(--poly-stroke)"
          />
        </g>

        <g className="mesh-drift-b" stroke="var(--spectrum-4)" strokeOpacity="0.5">
          <polygon className="mesh-outline" points="70,470 250,410 190,610" />
          <polygon className="mesh-outline" points="470,80 620,40 570,190" />
        </g>

        <g className="mesh-drift-a" stroke="var(--spectrum-2)" strokeOpacity="0.55">
          <polygon className="mesh-outline" points="250,140 470,110 420,300" />
          <polygon className="mesh-outline" points="590,380 750,350 690,540" />
        </g>

        <g className="mesh-drift-c" stroke="var(--spectrum-5)" strokeOpacity="0.45">
          <polygon className="mesh-outline" points="120,120 260,70 220,220" />
          <polygon className="mesh-outline" points="330,560 470,610 380,710" />
        </g>
      </svg>
    </div>
  );
}