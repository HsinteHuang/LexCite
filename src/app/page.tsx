import { getAllCases } from "@/lib/cases";
import { CaseDirectory } from "@/components/CaseDirectory";

export default function HomePage() {
  const cases = getAllCases();
  const deployedAtTw = new Intl.DateTimeFormat("zh-TW", {
    timeZone: "Asia/Taipei",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(new Date());

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 sm:py-10">
      <CaseDirectory cases={cases} />
      <div className="mt-10 border-t border-slate-200 pt-4 text-center text-xs text-slate-400">
        最後佈署時間：{deployedAtTw}（台灣時間 24 小時制）
      </div>
    </div>
  );
}
