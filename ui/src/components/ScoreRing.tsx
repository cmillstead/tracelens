import type { Band, Deduction } from "../lib/api-types.ts";

interface ScoreRingProps {
  score: number | null;
  band: Band | null;
  deductions?: Deduction[];
}

const BAND_LABEL: Record<string, string> = {
  sound: "sound",
  partial: "partial",
  "experiment-only": "experiment",
  observe: "observe",
};

export function ScoreRing({ score, band, deductions = [] }: ScoreRingProps) {
  const value = score ?? 0;
  const dash = `${Math.max(0, Math.min(100, value))} 100`;
  const bandClass = band ?? "observe";
  return (
    <div className="score-ring" title={deductions.map((d) => `${d.code}: -${d.points}`).join("\n")}>
      <svg viewBox="0 0 36 36" aria-hidden="true">
        <path className="score-ring__track" d="M18 2.8a15.2 15.2 0 1 1 0 30.4 15.2 15.2 0 0 1 0-30.4" />
        <path
          className={`score-ring__value score-ring__value--${bandClass}`}
          d="M18 2.8a15.2 15.2 0 1 1 0 30.4 15.2 15.2 0 0 1 0-30.4"
          pathLength="100"
          strokeDasharray={dash}
        />
      </svg>
      <span>{score ?? "--"}</span>
      <small>{band ? BAND_LABEL[band] : "unscored"}</small>
    </div>
  );
}
