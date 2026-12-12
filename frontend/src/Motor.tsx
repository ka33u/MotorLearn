// Axonometric drawing. All cross sections share the same shaft axis.
const seq = (n: number) => Array.from({ length: n }, (_, i) => i);
const point = (x: number, r: number, t: number) =>
  [x + 0.5 * r * Math.cos(t), r * Math.sin(t)].join(",");
function Disc({
  x,
  r,
  fill = "url(#face)",
  width = 1,
}: {
  x: number;
  r: number;
  fill?: string;
  width?: number;
}) {
  return (
    <ellipse
      cx={x}
      cy={0}
      rx={r * 0.5}
      ry={r}
      fill={fill}
      strokeWidth={width}
    />
  );
}
function Tube({
  x,
  to,
  r,
  fill = "url(#body)",
  face = "url(#face)",
}: {
  x: number;
  to: number;
  r: number;
  fill?: string;
  face?: string;
}) {
  return (
    <g>
      <path
        fill={fill}
        d={`M${x} ${-r} A ${r / 2} ${r} 0 0 0 ${x} ${r} H${to} V${-r}Z`}
      />
      <Disc x={to} r={r} fill={face} />
    </g>
  );
}
function Bolts({ x, r, n = 8 }: { x: number; r: number; n?: number }) {
  return (
    <g>
      {seq(n).map((i) => (
        <ellipse
          key={i}
          cx={x + 0.5 * r * Math.cos((i * 2 * Math.PI) / n)}
          cy={r * Math.sin((i * 2 * Math.PI) / n)}
          rx={3}
          ry={5}
          fill="#082755"
        />
      ))}
    </g>
  );
}
export function Motor() {
  return (
    <svg
      className="motor"
      viewBox="0 0 840 494"
      fill="none"
      stroke="#a3e7ff"
      strokeWidth="1"
      strokeLinejoin="round"
      aria-label="电机结构分解示意图"
      role="img"
    >
      <defs>
        {Object.entries({
          body: ["#298fff", "#1651a0", "#103571", "#256dde", "#112d63"],
          face: ["#1a5eb2", "#153b7b", "#092656"],
          steel: ["#eeffff", "#60c7ff", "#2773ce", "#13386f", "#499ffb"],
          wire: ["#f8e0a7", "#fb9142", "#a63f17", "#ffad54"],
        }).map(([id, colors]) => (
          <linearGradient key={id} id={id} x2="0" y2="1">
            {colors.map((c, i) => (
              <stop key={i} offset={i / (colors.length - 1)} stopColor={c} />
            ))}
          </linearGradient>
        ))}
      </defs>
      <g transform="translate(68 156) rotate(15)">
        <g opacity=".45" strokeDasharray="14 5 2 5">
          <path d="M-80 0H850 M-40 -120H750 M-30 120H740" />
          {[18, 239, 385, 557, 678].map((x) => (
            <g key={x}>
              <Disc x={x} r={143} fill="none" />
              <path d={`M${x} -177v345`} />
            </g>
          ))}
        </g>
        <Tube x={39} to={92} r={99} />
        {seq(11).map((i) => (
          <path
            opacity=".7"
            key={i}
            d={`M${48 - 48 * Math.sin(i * 0.31)} ${95 * Math.cos(i * 0.31)}h47`}
          />
        ))}
        <Tube x={76} to={89} r={114} />
        <path
          d="M129 74v51l-10 6v9h69v-15l-18-24m51-29v53l-10 6v9h66v-15l-18-24"
          fill="url(#body)"
        />
        <Tube x={94} to={264} r={102} />
        {seq(19).map((i) => {
          const a = Math.PI * 0.5 + (i * Math.PI) / 18;
          return (
            <polygon
              key={i}
              fill="url(#body)"
              points={[
                point(98, 102, a),
                point(105, 119, a),
                point(247, 119, a),
                point(259, 102, a),
              ].join(" ")}
            />
          );
        })}
        <path d="M107-94v-34l24-25h81v37l-24 22z" fill="url(#body)" />
        <path fill="#2369c2" d="M101-131l26-26h90l-26 26Z" />
        <path d="M101-131v7h90l26-27v-6m-26 26v37" />
        <rect x="124" y="-117" width="45" height="16" rx="2" fill="#173c78" />
        <path d="M129-112h26m-26 5h35" />
        <Tube x={254} to={268} r={118} fill="url(#steel)" />
        <Bolts x={268} r={109} n={12} />
        <Disc x={268} r={96} fill="#071e45" />
        <Disc x={268} r={89} fill="none" />
        <Tube x={338} to={392} r={92} fill="url(#steel)" />
        {seq(14).map((i) => (
          <path
            key={i}
            opacity=".5"
            d={`M${341 + i * 3.4} -92a46 92 0 0 0 0 184`}
          />
        ))}
        <Disc x={392} r={84} fill="#061e49" />
        {seq(32).map((i) => {
          const a = (2 * Math.PI * i) / 32;
          return (
            <path
              key={i}
              stroke="#ffc47f"
              strokeWidth=".9"
              fill="url(#wire)"
              d={`M${point(380, 83, a)} Q${point(449, 95, a)} ${point(408, 62, a)}L${point(410, 62, a + 0.153)} Q${point(449, 95, a + 0.16)} ${point(380, 83, a + 0.16)}Z`}
            />
          );
        })}
        <Disc x={407} r={58} fill="#0a2453" />
        <Tube x={453} to={710} r={16} fill="url(#steel)" />
        <Tube x={496} to={594} r={54} fill="url(#steel)" />
        {seq(16).map((i) => (
          <path
            key={i}
            stroke="#09356b"
            d={`M${point(497, 54, 1.57 + i * 0.187)}L${point(593, 54, 1.8 + i * 0.187)}`}
          />
        ))}
        <Tube x={582} to={595} r={55} />
        <Bolts x={595} r={45} />
        <Tube x={593} to={610} r={31} fill="url(#steel)" />
        <Tube x={606} to={676} r={17} fill="url(#steel)" />
        <Tube x={697} to={708} r={105} />
        <Bolts x={708} r={96} n={12} />
        <Disc x={708} r={84} />
        {seq(12).map((i) => (
          <path
            key={i}
            d={`M${point(708, 82, i * 0.524)} L${point(728, 34, i * 0.524)}L${point(708, 82, i * 0.524 + 0.072)}`}
            fill="#3170c6"
          />
        ))}
        <Tube x={707} to={736} r={36} />
        <Disc x={736} r={27} fill="#051533" />
        <Tube x={734} to={785} r={16} fill="url(#steel)" />
        <Disc x={785} r={6} fill="#0c316c" />
      </g>
      <g stroke="#7bd6ff" opacity=".88">
        <path d="M180 259l-55 68H55m346-177 54-79h64m77 231 41-87h57m-186 93-42 80h-73" />
        {[
          [180, 259],
          [401, 150],
          [596, 302],
          [508, 308],
        ].map(([x, y]) => (
          <circle key={x} cx={x} cy={y} r="4" fill="#e1fdff" />
        ))}
      </g>
      <g
        fill="#bfe6ff"
        stroke="none"
        fontSize="14"
        letterSpacing="2"
        fontFamily="monospace"
      >
        <text x="56" y="349">
          01 / FRAME
        </text>
        <text x="455" y="60">
          02 / STATOR
        </text>
        <text x="635" y="204">
          04 / END CAP
        </text>
        <text x="391" y="408">
          03 / ROTOR
        </text>
      </g>
    </svg>
  );
}
