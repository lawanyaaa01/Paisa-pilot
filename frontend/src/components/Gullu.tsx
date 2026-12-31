import type { ReactNode } from "react";

export type GulluMood = "happy" | "curious" | "worried" | "cheering" | "thinking" | "sleeping";

const CLAY = "var(--color-clay)";
const CLAY_DARK = "#9c4526";
const GLOW = "var(--color-haldi)";

const DESCRIPTIONS: Record<GulluMood, string> = {
  happy: "Gullu is smiling",
  curious: "Gullu is curious",
  worried: "Gullu looks worried",
  cheering: "Gullu is cheering",
  thinking: "Gullu is thinking",
  sleeping: "Gullu is asleep",
};

interface GulluProps {
  mood?: GulluMood;
  className?: string;
  /** Leave out the description when the text beside the robot already says it. */
  isDecorative?: boolean;
}

/** The robot: a round clay money pot with a coin slot, a dark visor and glowing eyes. */
export function Gullu({ mood = "happy", className = "w-32", isDecorative = true }: GulluProps) {
  const areArmsUp = mood === "cheering";
  return (
    <svg
      viewBox="0 0 160 176"
      className={`shrink-0 overflow-visible ${className}`}
      {...(isDecorative ? { "aria-hidden": true } : { role: "img", "aria-label": DESCRIPTIONS[mood] })}
    >
      <ellipse cx="80" cy="168" rx="44" ry="6" fill="#000" opacity="0.18" />

      {(mood === "thinking" || mood === "cheering") && (
        <g className="animate-coin">
          <circle cx="80" cy="18" r="11" fill={GLOW} stroke="#a87700" strokeWidth="2" />
          <text x="80" y="23" textAnchor="middle" fontSize="14" fontWeight="800" fill="#7a5600">
            ₹
          </text>
        </g>
      )}

      <Arm side="left" isUp={areArmsUp} />
      <Arm side="right" isUp={areArmsUp || mood === "curious"} isWaving={mood === "curious"} />

      <rect x="52" y="150" width="20" height="16" rx="7" fill={CLAY_DARK} />
      <rect x="88" y="150" width="20" height="16" rx="7" fill={CLAY_DARK} />

      <path
        d="M80 34c36 0 58 26 58 62 0 35-23 62-58 62s-58-27-58-62c0-36 22-62 58-62Z"
        fill={CLAY}
      />
      <path d="M40 58c8-11 20-17 33-18" stroke="#fff" strokeOpacity="0.35" strokeWidth="5" strokeLinecap="round" fill="none" />
      <rect x="56" y="29" width="48" height="13" rx="6.5" fill={CLAY_DARK} />
      <rect x="64" y="33.5" width="32" height="4" rx="2" fill="#2a1030" />

      <path d="M25 118q55 21 110 0" stroke={GLOW} strokeWidth="3" fill="none" />
      <path d="M33 134q47 17 94 0" stroke={GLOW} strokeWidth="3" fill="none" />
      {[40, 56, 72, 88, 104, 120].map((x, index) => (
        <circle key={x} cx={x} cy={[128, 132, 134.5, 134.5, 132, 128][index]} r="2.6" fill="#fff" />
      ))}

      <rect x="37" y="62" width="86" height="46" rx="21" fill="#2a1030" />
      <rect x="37" y="62" width="86" height="46" rx="21" fill="none" stroke="#fff" strokeOpacity="0.15" strokeWidth="2" />
      <Face mood={mood} />
    </svg>
  );
}

function Arm({
  side,
  isUp,
  isWaving = false,
}: {
  side: "left" | "right";
  isUp: boolean;
  isWaving?: boolean;
}) {
  const down = "M27 104q-16 6 -15 24";
  const up = "M27 96q-18 -8 -19 -28";
  const hand = isUp ? { cx: 8, cy: 65 } : { cx: 12, cy: 131 };
  return (
    <g transform={side === "right" ? "translate(160 0) scale(-1 1)" : undefined}>
      <g className={isWaving ? "animate-wave" : undefined}>
        <path d={isUp ? up : down} stroke={CLAY_DARK} strokeWidth="9" strokeLinecap="round" fill="none" />
        <circle {...hand} r="8" fill={CLAY} />
      </g>
    </g>
  );
}

function Face({ mood }: { mood: GulluMood }) {
  if (mood === "sleeping") {
    return (
      <g stroke={GLOW} strokeWidth="4" strokeLinecap="round" fill="none">
        <path d="M54 85q7 5 14 0M92 85q7 5 14 0" />
      </g>
    );
  }
  if (mood === "cheering") {
    return (
      <g stroke={GLOW} strokeWidth="5" strokeLinecap="round" fill="none">
        <path d="M53 86q8 -11 16 0M91 86q8 -11 16 0" />
        <path d="M71 95q9 8 18 0" strokeWidth="4" />
      </g>
    );
  }
  const mouth = {
    happy: "M71 95q9 7 18 0",
    curious: "M75 97h10",
    worried: "M71 99q9 -7 18 0",
    thinking: "M76 97h8",
  }[mood];
  return (
    <g>
      <g className={mood === "thinking" ? "animate-look" : undefined}>
        <rect className="animate-blink" x="55" y="74" width="12" height="17" rx="6" fill={GLOW} />
        <rect className="animate-blink" x="93" y="74" width="12" height="17" rx="6" fill={GLOW} />
      </g>
      {mood === "worried" && (
        <path d="M52 72l14 -4M108 72l-14 -4" stroke={GLOW} strokeWidth="3.5" strokeLinecap="round" />
      )}
      <path d={mouth} stroke={GLOW} strokeWidth="4" strokeLinecap="round" fill="none" />
    </g>
  );
}

/** What the robot says, with a tail that points at it. */
export function SpeechBubble({
  children,
  tail = "left",
  className = "",
}: {
  children: ReactNode;
  tail?: "left" | "bottom";
  className?: string;
}) {
  return (
    <div className={`relative rounded-sheet bg-paper p-4 text-jamun sm:p-5 ${className}`}>
      <span
        aria-hidden
        className={`absolute size-5 rotate-45 rounded-sm bg-paper ${
          tail === "left"
            ? "-top-2 left-12 sm:top-10 sm:-left-2"
            : "-bottom-2 left-1/2 -ml-2.5"
        }`}
      />
      <div className="relative">{children}</div>
    </div>
  );
}
