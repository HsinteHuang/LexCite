import { Info } from "lucide-react";

export function AiReviewBadge() {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-900">
      <Info aria-hidden="true" className="size-3.5" />
      AI整理未人工查證
    </span>
  );
}
