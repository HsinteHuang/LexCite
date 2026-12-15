import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, ExternalLink, FileText, Info } from "lucide-react";
import { getAllCases, getCaseBySlug } from "@/lib/cases";
import { CitationGraph } from "@/components/CitationGraph";
import { HighlightImageThumb } from "@/components/HighlightImageThumb";

export function generateStaticParams() {
  return getAllCases().map((c) => ({
    slug: c.slug,
  }));
}

function extractCaseCoreKey(text: string): string | null {
  const m = text.match(/(\d{2,3})\s*年度?\s*([\u4e00-\u9fff]{1,8})字第\s*(\d+)\s*號/);
  if (!m) return null;
  return `${m[1]}-${m[2]}-${m[3]}`;
}

function isDirectFjudUrl(url?: string): boolean {
  return Boolean(url && /\/FJUD\/data\.aspx\?/i.test(url) && /[?&]id=/i.test(url));
}

export default async function CaseDetailPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const rawJudgment = getCaseBySlug(slug);

  if (!rawJudgment) {
    notFound();
  }

  const allCases = getAllCases();
  const byFjudId = new Map(allCases.map((c) => [c.fjudId, c]));
  const byCourtCore = new Map<string, (typeof allCases)[number]>();
  const byUniqueCore = new Map<string, (typeof allCases)[number] | null>();
  for (const c of allCases) {
    const core = extractCaseCoreKey(c.caseNumber);
    if (!core) continue;
    byCourtCore.set(`${c.court}|${core}`, c);
    if (!byUniqueCore.has(core)) {
      byUniqueCore.set(core, c);
    } else {
      byUniqueCore.set(core, null);
    }
  }

  const judgment = {
    ...rawJudgment,
    citations: rawJudgment.citations.map((cit) => {
      const core = extractCaseCoreKey(cit.caseNumber);
      const matched =
        (cit.fjudId ? byFjudId.get(cit.fjudId) : undefined) ||
        (core ? byCourtCore.get(`${cit.court}|${core}`) : undefined) ||
        (core ? byUniqueCore.get(core) ?? undefined : undefined);

      if (!matched || matched.slug === rawJudgment.slug) {
        return cit;
      }
      return {
        ...cit,
        localSlug: cit.localSlug || matched.slug,
        fjudId: cit.fjudId || matched.fjudId,
        rocDate: cit.rocDate || matched.rocDate,
        fjudUrl: isDirectFjudUrl(cit.fjudUrl) ? cit.fjudUrl : matched.fjudUrl,
        fjudPdfUrl: cit.fjudPdfUrl || matched.fjudPdfUrl,
      };
    }),
  };

  return (
    <div className="mx-auto max-w-7xl space-y-6 px-4 py-8 sm:px-6">
      {/* Breadcrumb */}
      <div>
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 transition-colors"
        >
          <ArrowLeft className="h-4 w-4" />
          返回案件總覽
        </Link>
      </div>

      {/* Case Header Card */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2 text-xs font-semibold">
              <span className="rounded-md bg-slate-900 px-2.5 py-1 text-white">
                {judgment.court}
              </span>
              <span className="rounded-md bg-slate-100 px-2.5 py-1 text-slate-700">
                {judgment.caseType}案件
              </span>
              <span className="rounded-md bg-indigo-50 px-2.5 py-1 text-indigo-700">
                案由：{judgment.cause}
              </span>
              <span className="text-slate-500">{judgment.rocDate}</span>
              {judgment.slug === "TNHV-113-上-127-20260210-1" && (
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-amber-300 bg-amber-50 px-2.5 py-1 text-amber-900">
                  <Info aria-hidden="true" className="size-3.5" />
                  AI整理未人工查證
                </span>
              )}
            </div>
            <h1 className="text-2xl font-extrabold tracking-tight text-slate-900 sm:text-3xl">
              {judgment.title}
            </h1>
            <p className="max-w-3xl text-sm leading-relaxed text-slate-600">
              {judgment.overview}
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2.5">
            <a
              href={judgment.fjudUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 bg-white px-4 py-2.5 text-sm font-semibold text-slate-700 shadow-xs hover:bg-slate-100 transition-colors"
            >
              <ExternalLink className="h-4 w-4" />
              司法院線上閱讀
            </a>
            {judgment.fjudPdfUrl && (
              <a
                href={judgment.fjudPdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-xl bg-rose-600 px-4 py-2.5 text-sm font-semibold text-white shadow-xs hover:bg-rose-700 transition-colors"
              >
                <FileText className="h-4 w-4" />
                線上 PDF 閱讀
              </a>
            )}
          </div>
        </div>

        {/* Stance Statistics */}
        <div className="mt-6 grid grid-cols-2 gap-3 border-t border-slate-100 pt-5 sm:grid-cols-4">
          <div className="rounded-xl bg-slate-50 p-4">
            <div className="text-xs font-medium text-slate-500">引用總件數</div>
            <div className="mt-1 text-2xl font-extrabold text-slate-900">
              {judgment.stats.totalCitations}
            </div>
          </div>
          <div className="rounded-xl bg-emerald-50/70 p-4">
            <div className="text-xs font-semibold text-emerald-700">
              與本判決見解相符
            </div>
            <div className="mt-1 text-2xl font-extrabold text-emerald-700">
              {judgment.stats.alignedCount}
            </div>
          </div>
          <div className="rounded-xl bg-amber-50/70 p-4">
            <div className="text-xs font-semibold text-amber-700">
              只有部分支持
            </div>
            <div className="mt-1 text-2xl font-extrabold text-amber-700">
              {judgment.stats.partialCount}
            </div>
          </div>
          <div className="rounded-xl bg-sky-50/70 p-4">
            <div className="text-xs font-semibold text-sky-700">
              原審見解
            </div>
            <div className="mt-1 text-2xl font-extrabold text-sky-700">
              {judgment.stats.indirectLowerCount}
            </div>
          </div>
        </div>

        {/* Category Case Numbers Cards (matching stats cards styling) */}
        <div className="mt-3 grid gap-3 sm:grid-cols-3">
          {(
            [
              {
                key: "aligned",
                title: "與本判決見解相符｜判決字號",
                cardBg: "bg-emerald-50/70",
                titleColor: "text-emerald-700",
                pillClass: "border-emerald-200/80 bg-white/90 text-emerald-900",
                emptyText: "text-emerald-700/60",
              },
              {
                key: "partial",
                title: "只有部分支持｜判決字號",
                cardBg: "bg-amber-50/70",
                titleColor: "text-amber-700",
                pillClass: "border-amber-200/80 bg-white/90 text-amber-900",
                emptyText: "text-amber-700/60",
              },
              {
                key: "indirect_lower",
                title: "原審見解｜判決字號",
                cardBg: "bg-sky-50/70",
                titleColor: "text-sky-700",
                pillClass: "border-sky-200/80 bg-white/90 text-sky-900",
                emptyText: "text-sky-700/60",
              },
            ] as const
          ).map((group) => {
            const items = judgment.citations.filter(
              (c) => c.primaryStance === group.key
            );
            return (
              <div
                key={group.key}
                className={`rounded-xl p-4 ${group.cardBg}`}
              >
                <div className={`text-xs font-semibold ${group.titleColor}`}>
                  {group.title}
                </div>
                {items.length > 0 ? (
                  <ul className="mt-2.5 flex flex-wrap gap-1.5">
                    {items.map((c) => {
                      const secLabel =
                        c.citationType === "fact"
                          ? "事實援引"
                          : c.citationType === "record"
                          ? "卷證引用"
                          : c.attribution === "lower_affirmed"
                          ? "原審見解"
                          : c.attribution === "obiter"
                          ? "附帶說明"
                          : null;
                      return (
                        <li
                          key={c.id}
                          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium shadow-2xs ${group.pillClass}`}
                        >
                          <span>
                            {c.caseNumber}
                            {c.rocDate ? `（${c.rocDate}）` : ""}
                          </span>
                          {secLabel && (
                            <span
                              className={`rounded-full px-1.5 py-0.5 text-[10px] font-bold ${
                                c.citationType === "fact" || c.citationType === "record"
                                  ? "bg-indigo-100 text-indigo-800"
                                  : c.attribution === "lower_affirmed"
                                  ? "bg-sky-100 text-sky-800"
                                  : "bg-violet-100 text-violet-800"
                              }`}
                            >
                              {secLabel}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className={`mt-2.5 text-xs ${group.emptyText}`}>無</p>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* Hierarchy Graph (Option B: Graph-first right below stats) */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
        <h2 className="mb-4 text-lg font-bold text-slate-900">
          引用判決階層圖譜（本案判決 → 論點與法條 → 引用判決書）
        </h2>
        <CitationGraph judgment={judgment} />
      </section>

      {/* Issues & Arguments */}
      {(judgment.issues?.length || judgment.arguments?.length) ? (
        <section className="grid gap-6 lg:grid-cols-2">
          {/* 爭點 */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="mb-4 flex items-center gap-2">
              <span className="inline-block h-5 w-1.5 rounded-full bg-indigo-600" />
              <h2 className="text-lg font-bold text-slate-900">爭點</h2>
            </div>
            {judgment.issues && judgment.issues.length > 0 ? (
              <ol className="space-y-3">
                {judgment.issues.map((issue, idx) => (
                  <li
                    key={idx}
                    className="flex gap-3 rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 text-sm leading-relaxed text-slate-700"
                  >
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-100 text-xs font-bold text-indigo-700">
                      {idx + 1}
                    </span>
                    <span>{issue}</span>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="text-sm text-slate-400">尚無爭點摘要</p>
            )}
          </div>

          {/* 論點 */}
          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
            <div className="mb-4 flex items-center gap-2">
              <span className="inline-block h-5 w-1.5 rounded-full bg-emerald-600" />
              <h2 className="text-lg font-bold text-slate-900">論點</h2>
            </div>
            {judgment.arguments && judgment.arguments.length > 0 ? (
              <div className="space-y-3">
                {judgment.arguments.map((arg, idx) => (
                  <div
                    key={idx}
                    className="rounded-xl border border-slate-100 bg-slate-50/70 p-3.5 space-y-1"
                  >
                    <div className="text-xs font-bold text-emerald-700">
                      {arg.label}
                    </div>
                    <p className="text-sm leading-relaxed text-slate-700">
                      {arg.content}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-sm text-slate-400">尚無論點摘要</p>
            )}
          </div>
        </section>
      ) : null}

      {/* Judgment Reasoning */}
      {judgment.reasoning && judgment.reasoning.length > 0 ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xs">
          <div className="mb-5 flex flex-wrap items-center gap-2">
            <span className="inline-block h-5 w-1.5 rounded-full bg-slate-800" />
            <h2 className="text-lg font-bold text-slate-900">判決理由</h2>
            <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
              出處：得心證之理由
            </span>
          </div>
          <div className="relative space-y-4">
            {judgment.reasoning.map((item, idx) => {
              const isLast = idx === (judgment.reasoning?.length ?? 0) - 1;
              return (
                <div key={idx} className="relative flex gap-4">
                  {/* Custom legal section bullet + vertical connector */}
                  <div className="flex flex-col items-center">
                    <div className="flex h-8 min-w-[3.25rem] shrink-0 items-center justify-center rounded-lg border-2 border-slate-800 bg-transparent px-2 font-mono text-xs font-bold tracking-tight text-slate-800">
                      § {String(idx + 1).padStart(2, "0")}
                    </div>
                    {!isLast && (
                      <div className="mt-1.5 w-0.5 flex-1 bg-slate-200" />
                    )}
                  </div>

                  {/* Reasoning content card */}
                  <div className="flex-1 rounded-xl border border-slate-100 bg-slate-50/70 p-4 space-y-2">
                    <div className="text-xs font-bold text-slate-800">
                      {item.section}
                    </div>
                    <p className="text-sm leading-relaxed text-slate-700">
                      {item.summary}
                    </p>
                    {item.highlightImage && (
                      <HighlightImageThumb
                        src={item.highlightImage}
                        title={item.section}
                        page={item.highlightPage}
                      />
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ) : null}
    </div>
  );
}
