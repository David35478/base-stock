import type { ReactNode } from "react";

const INK = "#17161A";
const CREAM = "#F7EDD6";
const PAPER = "#F5D64C";

type Palette = {
  body: string;
  accent: string;
  eye?: string;
};

const PALETTES: Record<number, Palette> = {
  1: { body: "#AFD264", accent: "#7C9E3A", eye: "#7FD8C3" },
  2: { body: "#BDA2EA", accent: "#8B6BC4", eye: "#F7EDD6" },
  3: { body: "#F3A45E", accent: "#C97C36", eye: "#F7EDD6" },
  4: { body: "#7FD8C3", accent: "#4FA98F", eye: "#F7EDD6" },
  5: { body: "#F492AC", accent: "#C9657F", eye: "#F7EDD6" },
  6: { body: "#86BAEA", accent: "#5487BC", eye: "#7FD8C3" },
  7: { body: "#F7EDD6", accent: "#D9C9A6", eye: "#17161A" },
  8: { body: "#FBF7EC", accent: "#DED5C2", eye: "#17161A" },
};

const common = {
  stroke: INK,
  strokeWidth: 2.6,
  strokeLinejoin: "round" as const,
  strokeLinecap: "round" as const,
};

const SHAPES: Record<number, (c: Palette) => ReactNode> = {
  1: (c) => (
    <>
      <path d="M26 48 L17 24 L38 39 Z" fill={c.accent} />
      <path d="M74 48 L83 24 L62 39 Z" fill={c.accent} />
      <path d="M50 46 C29 46 19 62 19 86 V122 Q19 142 38 142 H62 Q81 142 81 122 V86 C81 62 71 46 50 46 Z" fill={c.body} />
      <path d="M19 106 C9 110 7 122 11 131" fill="none" />
      <path d="M81 106 C91 110 93 122 89 131" fill="none" />
      <ellipse cx="38" cy="80" rx="9" ry="8" fill={CREAM} />
      <ellipse cx="62" cy="80" rx="9" ry="8" fill={CREAM} />
      <circle cx="38" cy="81" r="3.4" fill={c.eye} stroke="none" />
      <circle cx="62" cy="81" r="3.4" fill={c.eye} stroke="none" />
      <path d="M29 75 q9 -5 18 0" fill="none" />
      <path d="M53 75 q9 -5 18 0" fill="none" />
      <path d="M43 100 q7 6 14 0" fill="none" />
      <path d="M25 62 q4 -8 10 -9" fill="none" strokeWidth={2} />
    </>
  ),
  2: (c) => (
    <>
      <path d="M42 54 L46 34 L52 50 L59 31 L61 52" fill={c.accent} />
      <circle cx="50" cy="94" r="41" fill={c.body} />
      <path d="M9 96 C1 104 2 116 8 121" fill="none" />
      <path d="M91 96 C99 104 98 116 92 121" fill="none" />
      <rect x="24" y="76" width="23" height="14" rx="5" fill={INK} />
      <rect x="53" y="76" width="23" height="14" rx="5" fill={INK} />
      <path d="M47 82 h6" fill="none" />
      <path d="M38 104 q12 9 24 0" fill="none" />
      <circle cx="34" cy="118" r="2" fill={c.accent} stroke="none" />
      <circle cx="66" cy="118" r="2" fill={c.accent} stroke="none" />
    </>
  ),
  3: (c) => (
    <>
      <path d="M27 41 L73 41 L69 27 Q69 17 50 17 Q31 17 31 27 Z" fill={c.accent} />
      <rect x="17" y="38" width="66" height="8" rx="4" fill={c.accent} />
      <path d="M50 48 C33 48 25 64 25 88 V122 Q25 142 42 142 H58 Q75 142 75 122 V88 C75 64 67 48 50 48 Z" fill={c.body} />
      <path d="M25 104 C15 108 13 120 17 129" fill="none" />
      <path d="M75 104 C85 108 87 120 83 129" fill="none" />
      <circle cx="50" cy="84" r="13" fill={CREAM} />
      <circle cx="50" cy="85" r="5.5" fill={INK} stroke="none" />
      <path d="M35 106 q15 13 30 0" fill="none" />
      <path d="M35 60 q6 -4 12 -3" fill="none" strokeWidth={2} />
    </>
  ),
  4: (c) => (
    <>
      <path d="M50 52 V30" fill="none" />
      <circle cx="50" cy="25" r="5.5" fill={c.body} />
      <path d="M50 54 C28 54 19 74 19 96 V118 Q19 140 41 140 H59 Q81 140 81 118 V96 C81 74 72 54 50 54 Z" fill={c.body} />
      <path d="M19 100 C9 104 7 116 12 126" fill="none" />
      <path d="M81 100 C91 104 93 116 88 126" fill="none" />
      <circle cx="39" cy="82" r="7.5" fill={CREAM} />
      <circle cx="61" cy="82" r="7.5" fill={CREAM} />
      <circle cx="39" cy="83" r="3" fill={INK} stroke="none" />
      <circle cx="61" cy="83" r="3" fill={INK} stroke="none" />
      <ellipse cx="50" cy="102" rx="5" ry="6" fill={INK} stroke="none" />
      <path d="M74 116 h16 v16 a4 4 0 0 1 -4 4 h-12 Z" fill={c.accent} />
    </>
  ),
  5: (c) => (
    <>
      <path d="M50 42 L36 32 L38 46 Z" fill={c.accent} />
      <path d="M50 42 L64 32 L62 46 Z" fill={c.accent} />
      <circle cx="50" cy="42" r="5" fill={c.accent} />
      <path d="M50 48 C30 48 22 64 22 88 V120 Q22 142 40 142 H60 Q78 142 78 120 V88 C78 64 70 48 50 48 Z" fill={c.body} />
      <path d="M22 104 C12 108 10 120 15 129" fill="none" />
      <path d="M78 104 C88 108 90 120 85 129" fill="none" />
      <path d="M31 82 q8 7 16 0" fill="none" />
      <path d="M53 82 q8 7 16 0" fill="none" />
      <path d="M43 100 q7 7 14 0" fill="none" />
      <circle cx="30" cy="94" r="1.6" fill={INK} stroke="none" />
      <circle cx="70" cy="94" r="1.6" fill={INK} stroke="none" />
      <circle cx="35" cy="104" r="1.6" fill={INK} stroke="none" />
      <circle cx="65" cy="104" r="1.6" fill={INK} stroke="none" />
    </>
  ),
  6: (c) => (
    <>
      <path d="M50 44 C33 44 25 60 25 84 V124 Q25 142 43 142 H57 Q75 142 75 124 V84 C75 60 67 44 50 44 Z" fill={c.body} />
      <rect x="20" y="68" width="60" height="18" rx="9" fill={INK} />
      <rect x="26" y="73" width="48" height="8" rx="4" fill={c.eye} stroke="none" />
      <circle cx="34" cy="77" r="2" fill={INK} stroke="none" />
      <circle cx="50" cy="77" r="2" fill={INK} stroke="none" />
      <circle cx="66" cy="77" r="2" fill={INK} stroke="none" />
      <path d="M38 104 q12 8 24 0" fill="none" />
      <path d="M25 108 C15 112 13 124 17 132" fill="none" />
      <path d="M75 108 C85 112 87 124 83 132" fill="none" />
      <circle cx="19" cy="64" r="6" fill={c.accent} />
      <circle cx="81" cy="64" r="6" fill={c.accent} />
    </>
  ),
  7: (c) => (
    <>
      <path d="M40 50 q10 -16 20 0" fill={c.accent} />
      <path d="M50 48 C29 48 21 64 21 88 V122 Q21 142 40 142 H60 Q79 142 79 122 V88 C79 64 71 48 50 48 Z" fill={c.body} />
      <path d="M21 106 C11 110 9 122 14 131" fill="none" />
      <path d="M79 106 C89 110 91 122 86 131" fill="none" />
      <circle cx="38" cy="80" r="7" fill={CREAM} />
      <circle cx="38" cy="80" r="2.6" fill={INK} stroke="none" />
      <circle cx="62" cy="80" r="11" fill="none" />
      <circle cx="62" cy="80" r="7" fill={CREAM} />
      <circle cx="62" cy="80" r="2.6" fill={INK} stroke="none" />
      <path d="M73 80 L79 116" fill="none" strokeWidth={1.8} />
      <path d="M36 96 q14 -8 28 0 q-14 4 -28 0 Z" fill={c.accent} />
      <path d="M41 108 q9 5 18 0" fill="none" />
    </>
  ),
  8: (c) => (
    <>
      <path d="M22 58 Q22 36 50 36 Q78 36 78 58 V128 q-7 -8 -14 0 q-7 8 -14 0 q-7 -8 -14 0 q-7 8 -14 0 Z" fill={c.body} />
      <rect x="41" y="86" width="18" height="16" rx="2" fill={INK} />
      <circle cx="38" cy="70" r="3" fill={INK} stroke="none" />
      <circle cx="62" cy="70" r="3" fill={INK} stroke="none" />
      <path d="M22 104 C12 108 10 120 15 128" fill="none" />
      <path d="M78 104 C88 108 90 120 85 128" fill="none" />
      <path d="M44 58 q6 4 12 0" fill="none" strokeWidth={2} />
    </>
  ),
};

function Char({ variant }: { variant: number }) {
  const draw = SHAPES[variant];
  if (!draw) return null;
  return <g {...common}>{draw(PALETTES[variant])}</g>;
}

export function Bogie({ variant, className }: { variant: number; className?: string }) {
  return (
    <svg
      viewBox="0 0 100 150"
      className={className}
      role="img"
      aria-hidden="true"
      focusable="false"
    >
      <Char variant={variant} />
    </svg>
  );
}

export function Parade() {
  const order = [2, 1, 4, 3, 6, 5, 8, 7];
  return (
    <div className="parade-row" aria-hidden="true">
      {order.map((v) => (
        <Bogie key={v} variant={v} className="bogie-char" />
      ))}
    </div>
  );
}

export function FramedScene() {
  return (
    <svg viewBox="0 0 470 300" role="img" aria-label="Two bogy agents watching a portfolio screen">
      <rect width="470" height="300" fill={CREAM} />
      <path d="M0 250 Q80 228 160 244 T320 240 T470 252 V300 H0 Z" fill="#CFE3B4" />
      <path d="M0 274 Q120 258 240 272 T470 268 V300 H0 Z" fill="#AFD264" />
      <circle cx="88" cy="48" r="17" fill="#FFFFFF" stroke={INK} strokeWidth="2.6" />
      <circle cx="112" cy="46" r="14" fill="#FFFFFF" stroke={INK} strokeWidth="2.6" />
      <circle cx="392" cy="66" r="16" fill="#FFFFFF" stroke={INK} strokeWidth="2.6" />
      <rect x="150" y="62" width="200" height="140" rx="8" fill={PAPER} stroke={INK} strokeWidth="3" />
      <rect x="164" y="76" width="172" height="112" rx="3" fill="#FFF8DD" stroke={INK} strokeWidth="2" />
      <path d="M176 168 L176 96 M176 168 L324 168" stroke={INK} strokeWidth="2" fill="none" />
      <rect x="192" y="132" width="18" height="36" fill="#7FD8C3" stroke={INK} strokeWidth="2" />
      <rect x="220" y="118" width="18" height="50" fill="#F3A45E" stroke={INK} strokeWidth="2" />
      <rect x="248" y="126" width="18" height="42" fill="#F492AC" stroke={INK} strokeWidth="2" />
      <rect x="276" y="104" width="18" height="64" fill="#BDA2EA" stroke={INK} strokeWidth="2" />
      <path d="M190 122 L224 108 L254 116 L292 92" fill="none" stroke="#E86A5E" strokeWidth="3" />
      <circle cx="292" cy="92" r="5" fill="#E86A5E" stroke={INK} strokeWidth="2" />
      <rect x="228" y="202" width="44" height="8" rx="3" fill={INK} />
      <path d="M250 210 V240" stroke={INK} strokeWidth="3" />
      <path d="M212 240 H288" stroke={INK} strokeWidth="4" />
      <g transform="translate(34 196) scale(0.62)">
        <Char variant={6} />
      </g>
      <g transform="translate(352 190) scale(0.66)">
        <Char variant={4} />
      </g>
      <path d="M60 240 q0 -26 20 -30 M60 240 q0 -18 -14 -24" stroke="#3F6B2E" strokeWidth="3" fill="none" />
      <circle cx="82" cy="206" r="7" fill="#7FD8C3" stroke={INK} strokeWidth="2" />
      <circle cx="45" cy="214" r="6" fill="#F492AC" stroke={INK} strokeWidth="2" />
    </svg>
  );
}

const stepStroke = {
  stroke: INK,
  strokeWidth: 2.6,
  strokeLinejoin: "round" as const,
  strokeLinecap: "round" as const,
};

const STEP_SCENES: Record<number, () => ReactNode> = {
  1: () => (
    <>
      <rect x="42" y="46" width="96" height="62" rx="8" fill="#86BAEA" {...stepStroke} />
      <path d="M42 62 h96" fill="none" {...stepStroke} />
      <circle cx="128" cy="88" r="7" fill={CREAM} {...stepStroke} />
      <rect x="56" y="34" width="60" height="22" rx="4" fill={CREAM} {...stepStroke} />
      <path d="M64 45 h30" stroke={INK} strokeWidth="2" />
      <circle cx="158" cy="42" r="16" fill={PAPER} {...stepStroke} />
      <path d="M158 34 v16 M151 42 h14" stroke={INK} strokeWidth="2.4" strokeLinecap="round" />
      <path d="M148 104 q-10 8 -4 16" stroke={INK} strokeWidth="2" fill="none" strokeDasharray="3 4" />
    </>
  ),
  2: () => (
    <>
      <rect x="30" y="52" width="50" height="34" rx="6" fill="#BDA2EA" {...stepStroke} />
      <path d="M80 63 h14 v12 H80" fill={CREAM} {...stepStroke} />
      <rect x="94" y="46" width="56" height="46" rx="8" fill="#7FD8C3" {...stepStroke} />
      <path d="M108 66 h14 M133 66 h6 M108 76 h26" stroke={INK} strokeWidth="2.2" strokeLinecap="round" />
      <path d="M150 40 l10 -10 M158 52 h14 M150 76 l10 10" stroke={INK} strokeWidth="2.4" strokeLinecap="round" />
      <path d="M40 32 v14 M33 39 h14" stroke={INK} strokeWidth="2" strokeLinecap="round" />
    </>
  ),
  3: () => (
    <>
      <path d="M52 30 h92 a10 10 0 0 1 10 10 v42 a10 10 0 0 1 -10 10 h-52 l-16 16 v-16 h-24 a10 10 0 0 1 -10 -10 V40 a10 10 0 0 1 10 -10 Z" fill={CREAM} {...stepStroke} />
      <path d="M62 52 h70 M62 64 h48" stroke={INK} strokeWidth="2.6" strokeLinecap="round" />
      <g transform="translate(126 74) scale(0.42)">
        <Char variant={1} />
      </g>
      <path d="M36 96 q-8 8 -2 18" stroke={INK} strokeWidth="2" fill="none" strokeDasharray="3 4" />
    </>
  ),
  4: () => (
    <>
      <path d="M40 104 h124" stroke={INK} strokeWidth="2.6" strokeLinecap="round" />
      <rect x="52" y="76" width="18" height="28" fill="#7FD8C3" {...stepStroke} />
      <rect x="80" y="62" width="18" height="42" fill="#F3A45E" {...stepStroke} />
      <rect x="108" y="46" width="18" height="58" fill="#BDA2EA" {...stepStroke} />
      <path d="M46 70 L86 52 L112 60 L146 30" fill="none" stroke={INK} strokeWidth="2.6" />
      <path d="M146 30 l-10 2 M146 30 l-2 10" fill="none" stroke={INK} strokeWidth="2.6" strokeLinecap="round" />
      <circle cx="160" cy="92" r="16" fill={PAPER} {...stepStroke} />
      <path d="M160 84 v16 M156 88 q4 -4 4 0 v8" fill="none" stroke={INK} strokeWidth="2" strokeLinecap="round" />
    </>
  ),
};

export function StepArt({ n }: { n: number }) {
  const scene = STEP_SCENES[n];
  if (!scene) return null;
  return (
    <svg viewBox="0 0 200 130" className="step-art" aria-hidden="true">
      {scene()}
    </svg>
  );
}

const iconProps = {
  fill: "none",
  stroke: INK,
  strokeWidth: 2.2,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

const FEATURE_ICONS: Record<string, ReactNode> = {
  debate: (
    <>
      <path d="M6 8 h20 a4 4 0 0 1 4 4 v11 a4 4 0 0 1 -4 4 h-9 l-6 6 v-6 H6 a4 4 0 0 1 -4 -4 V12 a4 4 0 0 1 4 -4 Z" fill="#7FD8C3" />
      <path d="M22 22 h12 a4 4 0 0 0 4 -4 V8 a4 4 0 0 0 -4 -4 h-6" fill="#F492AC" />
      <path d="M9 15 h10 M9 21 h6" />
    </>
  ),
  trade: (
    <>
      <path d="M8 42 L8 22 L18 14 L28 24" fill="#AFD264" />
      <path d="M8 22 L18 14 L28 24" fill="#7FD8C3" />
      <path d="M8 22 L28 22 L28 42 L8 42 Z" fill="#F3A45E" />
      <path d="M34 26 h8 v8 h-8 M34 30 h8" />
    </>
  ),
  clock: (
    <>
      <rect x="7" y="9" width="34" height="32" rx="4" fill={CREAM} />
      <path d="M7 18 h34 M15 5 v7 M33 5 v7" />
      <circle cx="24" cy="30" r="8" fill={PAPER} />
      <path d="M24 26 v4 l3 3" />
    </>
  ),
  log: (
    <>
      <path d="M11 6 h18 l8 8 v28 H11 Z" fill={CREAM} />
      <path d="M29 6 v8 h8" fill="#7FD8C3" />
      <path d="M17 24 h14 M17 31 h14 M17 17 h6" />
      <circle cx="33" cy="35" r="6" fill="#F492AC" />
      <path d="M31 35 l2 2 l4 -4" strokeWidth="1.8" />
    </>
  ),
};

export function FeatureIcon({ name }: { name: string }) {
  const art = FEATURE_ICONS[name];
  if (!art) return null;
  return (
    <svg viewBox="0 0 48 48" className="feature-icon" aria-hidden="true" {...iconProps}>
      {art}
    </svg>
  );
}

export const NAV_GLYPHS = {
  grid: (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
      {[3, 8, 13].map((y) =>
        [3, 8, 13].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.3" fill="currentColor" />)
      )}
    </svg>
  ),
  down: (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
      <path d="M8 3 v9 M4 9 l4 4 l4 -4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  ),
  right: (
    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
      <path d="M3 8 h9 M8 4 l4 4 l-4 4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  ),
};
