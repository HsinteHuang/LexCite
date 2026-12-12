import type { StanceType } from "@/types/judgment";

export const STANCE_META: Record<
  StanceType,
  {
    label: string;
    badgeClass: string;
    borderClass: string;
    edgeColor: string;
    dotClass: string;
  }
> = {
  aligned: {
    label: "見解相符",
    badgeClass: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/20",
    borderClass: "border-emerald-400 hover:border-emerald-500",
    edgeColor: "#10b981",
    dotClass: "bg-emerald-500",
  },
  partial: {
    label: "部分支持",
    badgeClass: "bg-amber-50 text-amber-700 ring-1 ring-amber-600/20",
    borderClass: "border-amber-400 hover:border-amber-500",
    edgeColor: "#f59e0b",
    dotClass: "bg-amber-500",
  },
  indirect_lower: {
    label: "原審見解",
    badgeClass: "bg-sky-50 text-sky-700 ring-1 ring-sky-600/20",
    borderClass: "border-sky-400 hover:border-sky-500",
    edgeColor: "#0ea5e9",
    dotClass: "bg-sky-500",
  },
};

export function StanceBadge({ stance }: { stance: StanceType }) {
  const meta = STANCE_META[stance];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${meta.badgeClass}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />
      {meta.label}
    </span>
  );
}
