import type {
  AttributionType,
  CitationType,
  FactSupportType,
  FidelityType,
  StanceType,
} from "@/types/judgment";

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
  lower_affirmed: {
    label: "原審見解（最高法院維持）",
    badgeClass: "bg-cyan-50 text-cyan-700 ring-1 ring-cyan-600/20",
    borderClass: "border-cyan-400 hover:border-cyan-500",
    edgeColor: "#06b6d4",
    dotClass: "bg-cyan-500",
  },
  not_found: {
    label: "原文找不到",
    badgeClass: "bg-rose-50 text-rose-700 ring-1 ring-rose-600/20",
    borderClass: "border-rose-400 hover:border-rose-500",
    edgeColor: "#f43f5e",
    dotClass: "bg-rose-500",
  },
  unverified: {
    label: "未核對",
    badgeClass: "bg-slate-100 text-slate-600 ring-1 ring-slate-400/30",
    borderClass: "border-slate-300 hover:border-slate-400",
    edgeColor: "#64748b",
    dotClass: "bg-slate-400",
  },
};

export const SECONDARY_ATTRIBUTION_META: Partial<
  Record<
    AttributionType,
    {
      label: string;
      badgeClass: string;
      dotClass: string;
    }
  >
> = {
  lower_affirmed: {
    label: "原審見解",
    badgeClass: "bg-sky-50 text-sky-700 ring-1 ring-sky-600/25",
    dotClass: "bg-sky-500",
  },
  obiter: {
    label: "附帶說明",
    badgeClass: "bg-violet-50 text-violet-700 ring-1 ring-violet-600/25",
    dotClass: "bg-violet-500",
  },
};

export const FACT_SUPPORT_META: Record<
  FactSupportType,
  {
    label: string;
    badgeClass: string;
    dotClass: string;
  }
> = {
  supported: {
    label: "事實相符",
    badgeClass: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-600/25",
    dotClass: "bg-emerald-500",
  },
  partial: {
    label: "部分相符",
    badgeClass: "bg-amber-50 text-amber-700 ring-1 ring-amber-600/25",
    dotClass: "bg-amber-500",
  },
  not_supported: {
    label: "事實不符",
    badgeClass: "bg-rose-50 text-rose-700 ring-1 ring-rose-600/25",
    dotClass: "bg-rose-500",
  },
  unverified: {
    label: "未核對",
    badgeClass: "bg-slate-100 text-slate-600 ring-1 ring-slate-400/30",
    dotClass: "bg-slate-400",
  },
};

export function StanceBadge({
  stance,
  attribution,
  citationType,
  factSupport,
}: {
  stance: StanceType;
  attribution?: AttributionType | null;
  fidelity?: FidelityType | null;
  citationType?: CitationType;
  factSupport?: FactSupportType | null;
}) {
  if (citationType === "fact" || citationType === "record") {
    const mainLabel = citationType === "record" ? "卷證引用" : "事實援引";
    const supportMeta =
      FACT_SUPPORT_META[factSupport ?? "unverified"] ?? FACT_SUPPORT_META.unverified;
    return (
      <span className="inline-flex flex-wrap items-center gap-1.5">
        <span className="inline-flex items-center gap-1.5 rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 ring-1 ring-indigo-600/25">
          <span className="h-1.5 w-1.5 rounded-full bg-indigo-500" />
          {mainLabel}
        </span>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${supportMeta.badgeClass}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${supportMeta.dotClass}`} />
          {supportMeta.label}
        </span>
      </span>
    );
  }

  const meta = STANCE_META[stance] ?? STANCE_META.unverified;
  const showSecondary =
    attribution &&
    stance !== "lower_affirmed" &&
    stance !== "not_found" &&
    stance !== "unverified" &&
    SECONDARY_ATTRIBUTION_META[attribution];

  return (
    <span className="inline-flex flex-wrap items-center gap-1.5">
      <span
        className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${meta.badgeClass}`}
      >
        <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} />
        {meta.label}
      </span>
      {showSecondary && (
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${showSecondary.badgeClass}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${showSecondary.dotClass}`} />
          {showSecondary.label}
        </span>
      )}
    </span>
  );
}
