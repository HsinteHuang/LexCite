"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  FileText,
  RefreshCw,
  Search,
} from "lucide-react";
import type { JudgmentCase } from "@/types/judgment";
import { AiReviewBadge } from "./AiReviewBadge";

type ParsedInput =
  | { kind: "valid_fjud"; fjudId: string; normalizedUrl: string }
  | { kind: "invalid_url"; reason: string }
  | { kind: "keyword" };

function parseUserInput(raw: string): ParsedInput {
  const trimmed = raw.trim();
  if (!trimmed) return { kind: "keyword" };

  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    if (/^https?:\/\//i.test(trimmed)) {
      return {
        kind: "invalid_url",
        reason: "網址格式不正確，請確認後再試。",
      };
    }
    return { kind: "keyword" };
  }

  if (url.protocol !== "https:" && url.protocol !== "http:") {
    return {
      kind: "invalid_url",
      reason: "僅支援 http 或 https 網址。",
    };
  }

  if (url.hostname.toLowerCase() !== "judgment.judicial.gov.tw") {
    return {
      kind: "invalid_url",
      reason:
        "僅支援司法院裁判書系統連結（judgment.judicial.gov.tw），不接受其他網站網址。",
    };
  }

  const pathLower = url.pathname.toLowerCase();
  if (
    pathLower !== "/fjud/data.aspx" &&
    pathLower !== "/law_mobile_fjud/fjud/data.aspx"
  ) {
    return {
      kind: "invalid_url",
      reason:
        "請貼上單筆裁判書頁面連結（格式如：https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=...）。",
    };
  }

  const ty = url.searchParams.get("ty");
  if (ty && ty.toUpperCase() !== "JD") {
    return {
      kind: "invalid_url",
      reason: "目前僅支援裁判書（ty=JD）連結。",
    };
  }

  const idParam = url.searchParams.get("id");
  if (!idParam) {
    return {
      kind: "invalid_url",
      reason: "司法院連結缺少必要的 id 參數。",
    };
  }

  const decodedId = decodeURIComponent(idParam).trim();
  // Expected FJUD id format: e.g. TPDM,114,訴,51,20260416,2
  const parts = decodedId.split(",").map((p) => p.trim());
  if (parts.length < 5 || !/^[A-Z0-9]{3,6}$/i.test(parts[0])) {
    return {
      kind: "invalid_url",
      reason:
        "司法院裁判書 id 格式不符（應包含法院代碼、年度、字別、案號與日期）。",
    };
  }

  return {
    kind: "valid_fjud",
    fjudId: decodedId,
    normalizedUrl: url.toString(),
  };
}

function buildQueueIssueUrl(rawUrl: string, fjudId: string): string {
  const title = `[Parse] ${fjudId}`;
  const body = [
    "### 待解析司法院判決書",
    "",
    `- **判決 ID**：\`${fjudId}\``,
    `- **司法院連結**：${rawUrl.trim()}`,
    "",
    "---",
    "送出此 Issue 後，即可於 LexCite 工作環境執行「處理佇列」進行解析並發布至 GitHub Pages。",
  ].join("\n");

  const params = new URLSearchParams({
    title,
    body,
    labels: "pending",
  });
  return `https://github.com/HsinteHuang/LexCite/issues/new?${params.toString()}`;
}

const GAS_QUEUE_URL = (process.env.NEXT_PUBLIC_GAS_QUEUE_URL || "").trim();

type QueueItem = {
  fjudId: string;
  url: string;
  status: string;
  note?: string;
  createdAt: string;
};

export function CaseDirectory({ cases }: { cases: JudgmentCase[] }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [submittingQueue, setSubmittingQueue] = useState(false);
  const [pendingQueue, setPendingQueue] = useState<QueueItem[]>([]);
  const [loadingQueue, setLoadingQueue] = useState(false);
  const [showQueuePanel, setShowQueuePanel] = useState(false);
  const [notice, setNotice] = useState<{
    message: string;
    queueUrl?: string;
    pendingTarget?: { fjudId: string; url: string };
    isError?: boolean;
    isSuccess?: boolean;
  } | null>(null);

  const fetchPendingQueue = useCallback(async () => {
    if (!GAS_QUEUE_URL) return;
    setLoadingQueue(true);
    try {
      const resp = await fetch(GAS_QUEUE_URL, { method: "GET" });
      const data = (await resp.json()) as {
        ok?: boolean;
        pendingItems?: QueueItem[];
      };
      if (data.ok && Array.isArray(data.pendingItems)) {
        setPendingQueue(data.pendingItems);
      }
    } catch {
      // Ignore transient read errors
    } finally {
      setLoadingQueue(false);
    }
  }, []);

  useEffect(() => {
    fetchPendingQueue();
  }, [fetchPendingQueue]);

  const filteredCases = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return cases;
    const parsed = parseUserInput(query);
    return cases.filter((c) => {
      if (
        parsed.kind === "valid_fjud" &&
        c.fjudId.toLowerCase() === parsed.fjudId.toLowerCase()
      ) {
        return true;
      }
      return (
        c.title.toLowerCase().includes(q) ||
        c.caseNumber.toLowerCase().includes(q) ||
        c.court.toLowerCase().includes(q) ||
        c.cause.toLowerCase().includes(q) ||
        c.fjudId.toLowerCase().includes(q)
      );
    });
  }, [cases, query]);

  const handleAnalyzeSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    const parsed = parseUserInput(query);

    if (parsed.kind === "invalid_url") {
      setNotice({
        message: parsed.reason,
        isError: true,
      });
      return;
    }

    if (parsed.kind === "valid_fjud") {
      const match = cases.find(
        (c) => c.fjudId.toLowerCase() === parsed.fjudId.toLowerCase()
      );
      if (match) {
        router.push(`/cases/${encodeURIComponent(match.slug)}`);
        return;
      }
      if (GAS_QUEUE_URL) {
        setNotice({
          message: `此連結（${parsed.fjudId}）尚未收錄於 LexCite 靜態資料庫中。可直接送入 Google Drive 待解析佇列（免登入）。`,
          pendingTarget: {
            fjudId: parsed.fjudId,
            url: parsed.normalizedUrl,
          },
        });
      } else {
        setNotice({
          message: `此連結（${parsed.fjudId}）尚未收錄於 LexCite 靜態資料庫中。你可以將它加入解析佇列，稍後統一處理並發布。`,
          queueUrl: buildQueueIssueUrl(parsed.normalizedUrl, parsed.fjudId),
        });
      }
      return;
    }

    if (filteredCases.length === 1) {
      router.push(`/cases/${encodeURIComponent(filteredCases[0].slug)}`);
    } else if (filteredCases.length === 0) {
      setNotice({
        message:
          "找不到符合條件的已收錄判決案件。若要解析新案件，請貼上完整的司法院判決書連結。",
      });
    }
  };

  const handleEnqueueToGDrive = async () => {
    if (!GAS_QUEUE_URL || !notice?.pendingTarget || submittingQueue) return;
    setSubmittingQueue(true);
    try {
      const resp = await fetch(GAS_QUEUE_URL, {
        method: "POST",
        headers: { "Content-Type": "text/plain;charset=utf-8" },
        body: JSON.stringify(notice.pendingTarget),
      });
      const data = (await resp.json()) as {
        ok?: boolean;
        message?: string;
        error?: string;
      };
      if (data.ok) {
        setNotice({
          message: data.message || "已成功加入 Google Drive 待解析佇列。",
          isSuccess: true,
        });
        setShowQueuePanel(true);
        fetchPendingQueue();
      } else {
        setNotice({
          message: data.error || "送出失敗，請稍後再試。",
          isError: true,
        });
      }
    } catch {
      setNotice({
        message: "無法連線至 Google Drive 佇列服務，請稍後再試。",
        isError: true,
      });
    } finally {
      setSubmittingQueue(false);
    }
  };

  return (
    <div className="space-y-10">
      {/* Hero & Search / URL Entry */}
      <section className="rounded-3xl border border-slate-200 bg-white p-6 shadow-xs sm:p-10">
        <div className="mx-auto max-w-3xl text-center space-y-4">
          <div className="inline-flex items-center gap-2 rounded-full bg-indigo-50 px-3 py-1 text-xs font-semibold text-indigo-700">
            靜態裁判書引用圖譜平台
          </div>
          <h1 className="text-3xl font-extrabold tracking-tight text-slate-900 sm:text-4xl">
            探索司法判決的引用脈絡與見解立場
          </h1>
          <p className="text-sm leading-relaxed text-slate-600 sm:text-base">
            貼上司法院裁判書連結，檢視引用階層圖、立場統計與原文段落；亦可輸入關鍵字篩選已收錄案件。
          </p>

          <form
            onSubmit={handleAnalyzeSubmit}
            className="mt-6 flex flex-col gap-3 sm:flex-row"
          >
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setNotice(null);
                }}
                placeholder="貼上司法院裁判書連結（https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=...）或搜尋已收錄案件"
                className="w-full rounded-xl border border-slate-300 bg-slate-50 py-3 pl-10 pr-4 text-sm text-slate-900 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/20"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-slate-900 px-6 py-3 text-sm font-semibold text-white shadow-xs hover:bg-indigo-600 transition-colors cursor-pointer"
            >
              分析檢視
              <ArrowRight className="h-4 w-4" />
            </button>
          </form>

          {notice && (
            <div
              className={`flex flex-col items-start justify-between gap-3 rounded-xl border px-4 py-3 text-left text-xs sm:flex-row sm:items-center ${
                notice.isError
                  ? "border-rose-200 bg-rose-50 text-rose-900"
                  : notice.isSuccess
                    ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                    : "border-amber-200 bg-amber-50 text-amber-900"
              }`}
            >
              <span>{notice.message}</span>
              {notice.pendingTarget && (
                <button
                  type="button"
                  onClick={handleEnqueueToGDrive}
                  disabled={submittingQueue}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs hover:bg-amber-700 disabled:opacity-60 transition-colors cursor-pointer"
                >
                  {submittingQueue ? "送出中..." : "加入 Google Drive 佇列"}
                  <ArrowRight className="h-3.5 w-3.5" />
                </button>
              )}
              {notice.queueUrl && (
                <a
                  href={notice.queueUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-lg bg-amber-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs hover:bg-amber-700 transition-colors"
                >
                  提交至解析佇列
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              )}
            </div>
          )}
        </div>
      </section>

      {/* Case List */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold text-slate-900">
            已解析收錄案件（{filteredCases.length}）
          </h2>
          {GAS_QUEUE_URL ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setShowQueuePanel((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800 hover:bg-amber-100 transition-colors cursor-pointer"
              >
                <Clock className="h-3.5 w-3.5" />
                Google Drive 待解析佇列（{pendingQueue.length}）
                {showQueuePanel ? (
                  <ChevronUp className="h-3.5 w-3.5" />
                ) : (
                  <ChevronDown className="h-3.5 w-3.5" />
                )}
              </button>
              <button
                type="button"
                onClick={fetchPendingQueue}
                disabled={loadingQueue}
                title="重新整理佇列"
                className="inline-flex items-center justify-center rounded-full border border-slate-200 bg-white p-1.5 text-slate-500 hover:bg-slate-50 hover:text-slate-800 disabled:opacity-50 transition-colors cursor-pointer"
              >
                <RefreshCw
                  className={`h-3.5 w-3.5 ${loadingQueue ? "animate-spin" : ""}`}
                />
              </button>
            </div>
          ) : (
            <a
              href="https://github.com/HsinteHuang/LexCite/issues?q=is%3Aopen+label%3Apending"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-slate-900 transition-colors"
            >
              檢視待處理佇列 ↗
            </a>
          )}
        </div>

        {GAS_QUEUE_URL && showQueuePanel && (
          <div className="rounded-2xl border border-amber-200 bg-amber-50/50 p-4 space-y-3">
            <div className="flex items-center justify-between text-xs font-semibold text-amber-900">
              <span>Google Drive 待解析佇列（{pendingQueue.length} 筆）</span>
              <span className="text-[11px] font-normal text-amber-700">
                儲存於 Google Drive `pending_queue.json`
              </span>
            </div>
            {pendingQueue.length === 0 ? (
              <p className="text-xs text-slate-500 py-2">
                目前沒有待處理的判決書。
              </p>
            ) : (
              <ul className="divide-y divide-amber-200/70 rounded-xl border border-amber-200/80 bg-white">
                {pendingQueue.map((item) => (
                  <li
                    key={item.fjudId}
                    className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <span
                        className={`inline-flex shrink-0 items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                          item.status === "graphed"
                            ? "bg-emerald-100 text-emerald-800"
                            : item.status === "waiting_archive"
                              ? "bg-slate-100 text-slate-700"
                              : "bg-amber-100 text-amber-800"
                        }`}
                      >
                        {item.status === "processing"
                          ? "處理中"
                          : item.status === "graphed"
                            ? "初版已建圖（待補截圖）"
                            : item.status === "waiting_archive"
                              ? "待資料庫收錄"
                              : "排隊中"}
                      </span>
                      <span className="font-mono font-semibold text-slate-800 truncate">
                        {item.fjudId}
                      </span>
                      {item.note && (
                        <span className="text-[11px] text-slate-500">
                          （{item.note}）
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-3 text-[11px] text-slate-500">
                      {item.createdAt && (
                        <span>
                          {new Date(item.createdAt).toLocaleString("zh-TW", {
                            hour12: false,
                          })}
                        </span>
                      )}
                      {item.status === "graphed" && (
                        <Link
                          href={`/cases/${encodeURIComponent(item.fjudId.replace(/,/g, "-"))}`}
                          className="inline-flex items-center gap-1 font-semibold text-emerald-700 hover:text-emerald-900"
                        >
                          檢視初版圖譜
                        </Link>
                      )}
                      {item.url && (
                        <a
                          href={item.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:text-indigo-800"
                        >
                          原文 <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {filteredCases.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-12 text-center text-sm text-slate-500">
            沒有符合「{query}」的判決案件。
          </div>
        ) : (
          <div className="grid gap-5 md:grid-cols-2">
            {filteredCases.map((item) => (
              <div
                key={item.slug}
                className="group flex flex-col justify-between rounded-2xl border border-slate-200 bg-white p-6 shadow-xs transition-all hover:border-indigo-300 hover:shadow-md"
              >
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-700">
                      {item.court} ｜ {item.caseType}
                    </span>
                    <span className="text-xs text-slate-500">
                      {item.rocDate}
                    </span>
                    <AiReviewBadge />
                  </div>
                  <Link
                    href={`/cases/${encodeURIComponent(item.slug)}`}
                    className="block text-lg font-bold text-slate-900 group-hover:text-indigo-600 transition-colors"
                  >
                    {item.caseNumber}（{item.cause}）
                  </Link>
                  <p className="line-clamp-2 text-sm leading-relaxed text-slate-600">
                    {item.overview}
                  </p>

                  {/* Mini Stance Stats */}
                  <div className="flex flex-wrap gap-2 pt-1 text-xs font-semibold">
                    <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-emerald-700">
                      見解相符：{item.stats.alignedCount}
                    </span>
                    <span className="rounded-full bg-amber-50 px-2.5 py-1 text-amber-700">
                      部分支持：{item.stats.partialCount}
                    </span>
                    <span className="rounded-full bg-sky-50 px-2.5 py-1 text-sky-700">
                      原審見解：{item.stats.indirectLowerCount}
                    </span>
                  </div>
                </div>

                <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
                  <div className="flex items-center gap-3 text-xs font-medium text-slate-500">
                    <a
                      href={item.fjudUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 hover:text-slate-900"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                      司法院網頁
                    </a>
                    {item.fjudPdfUrl && (
                      <a
                        href={item.fjudPdfUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-rose-600 hover:text-rose-700"
                      >
                        <FileText className="h-3.5 w-3.5" />
                        PDF
                      </a>
                    )}
                  </div>
                  <Link
                    href={`/cases/${encodeURIComponent(item.slug)}`}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-50 px-3.5 py-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 transition-colors"
                  >
                    開啟引用階層圖
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
