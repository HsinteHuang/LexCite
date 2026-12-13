"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ExternalLink,
  FileText,
  X,
  BookOpen,
  Image as ImageIcon,
  ZoomIn,
  Copy,
  Check,
  GitFork,
} from "lucide-react";
import type { CitedJudgment } from "@/types/judgment";
import { StanceBadge } from "./StanceBadge";

interface CitationModalProps {
  citation: CitedJudgment | null;
  onClose: () => void;
}

const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH || "";

function withBasePath(src: string): string {
  if (src.startsWith("http://") || src.startsWith("https://")) return src;
  return `${BASE_PATH}${src.startsWith("/") ? src : `/${src}`}`;
}

function isDirectFjudJudgmentUrl(url?: string): boolean {
  if (!url) return false;
  return /\/FJUD\/data\.aspx\?/i.test(url) && /[?&]id=/i.test(url);
}

export function CitationModal({ citation, onClose }: CitationModalProps) {
  const [zoomedImg, setZoomedImg] = useState<{
    src: string;
    title: string;
    page?: number;
  } | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setCopied(false);
    if (!citation) {
      setZoomedImg(null);
      return;
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (zoomedImg) {
          setZoomedImg(null);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [citation, zoomedImg, onClose]);

  if (!citation) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-labelledby="citation-modal-title"
    >
      <div
        className="flex max-h-[88vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 bg-slate-50 px-6 py-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <StanceBadge
                stance={citation.primaryStance}
                attribution={citation.attribution}
                fidelity={citation.fidelity}
                citationType={citation.citationType}
                factSupport={citation.factSupport}
              />
              <span className="rounded bg-slate-200/70 px-2 py-0.5 text-xs font-medium text-slate-700">
                {citation.caseCategory}
              </span>
            </div>
            <h2
              id="citation-modal-title"
              className="text-lg font-bold text-slate-900"
            >
              {citation.caseNumber}
            </h2>
            <p className="text-xs text-slate-500">
              {citation.court}
              {citation.rocDate ? ` ｜ 判決日期：${citation.rocDate}` : ""}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700 transition-colors"
            aria-label="關閉視窗"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {/* Summary */}
          <div className="rounded-xl border border-indigo-100 bg-indigo-50/60 p-4">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-indigo-700">
              <BookOpen className="h-3.5 w-3.5" />
              引用重點說明
            </div>
            <p className="text-sm leading-relaxed text-slate-700">
              {citation.summary}
            </p>
          </div>

          {/* Citation Verification Details */}
          {(citation.sourceLocation ||
            (citation.missingClauses && citation.missingClauses.length > 0) ||
            citation.omittedText) && (
            <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-2.5">
              <div className="text-xs font-bold text-slate-700">
                原文核對細節
              </div>
              {citation.sourceLocation && (
                <div className="text-xs text-slate-600">
                  <span className="font-semibold text-slate-700">原文位置：</span>
                  {citation.sourceLocation}
                </div>
              )}
              {citation.missingClauses && citation.missingClauses.length > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-2.5 text-xs text-amber-900 space-y-1">
                  <div className="font-semibold text-amber-800">
                    {citation.factSupport ? "未核對相符的事實要素：" : "被引用裁判原文未見之分句："}
                  </div>
                  <ul className="list-disc pl-4 space-y-0.5">
                    {citation.missingClauses.map((clause, i) => (
                      <li key={i}>{clause}</li>
                    ))}
                  </ul>
                </div>
              )}
              {citation.omittedText && (
                <div className="text-xs text-slate-600">
                  <span className="font-semibold text-slate-700">
                    {citation.factSupport ? "核對備註：" : "引用方省略內容："}
                  </span>
                  {citation.omittedText}
                </div>
              )}
            </div>
          )}

          {/* Related Issue & Argument */}
          {(citation.relatedIssue || citation.relatedArgument) && (
            <div className="grid gap-3 sm:grid-cols-2">
              {citation.relatedIssue && (
                <div className="rounded-xl border border-indigo-100 bg-white p-3.5 space-y-1">
                  <div className="text-[11px] font-bold text-indigo-700">
                    對應爭點
                  </div>
                  <p className="text-xs leading-relaxed text-slate-700">
                    {citation.relatedIssue}
                  </p>
                </div>
              )}
              {citation.relatedArgument && (
                <div className="rounded-xl border border-emerald-100 bg-white p-3.5 space-y-1">
                  <div className="text-[11px] font-bold text-emerald-700">
                    對應論點
                  </div>
                  <p className="text-xs leading-relaxed text-slate-700">
                    {citation.relatedArgument}
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Occurrences */}
          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">
              本判決引用內容（共 {citation.occurrences.length} 處）
            </h3>
            {citation.occurrences.map((occ, idx) => (
              <div
                key={idx}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-slate-600">
                    第 {idx + 1} 處 ｜ {occ.section}
                  </span>
                  <StanceBadge stance={occ.stance} />
                </div>
                <blockquote className="border-l-2 border-slate-300 pl-3 text-sm leading-relaxed text-slate-700 whitespace-pre-line">
                  {occ.excerpt}
                </blockquote>

                {occ.highlightImage && (
                  <div className="pt-1 space-y-1.5">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-slate-600">
                      <span className="inline-flex items-center gap-1">
                        <ImageIcon className="h-3.5 w-3.5 text-indigo-600" />
                        判決書畫重點截圖
                        {occ.highlightPage ? `（第 ${occ.highlightPage} 頁）` : ""}
                      </span>
                      <span className="text-slate-400">點擊可放大</span>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        setZoomedImg({
                          src: withBasePath(occ.highlightImage!),
                          title: `${citation.caseNumber}（第 ${idx + 1} 處）`,
                          page: occ.highlightPage,
                        })
                      }
                      className="group relative block w-full cursor-zoom-in overflow-hidden rounded-lg border border-slate-200 bg-white"
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      <img
                        src={withBasePath(occ.highlightImage)}
                        alt={`${citation.caseNumber} 重點截圖`}
                        className="w-full object-contain"
                      />
                      <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-slate-900/75 px-2 py-1 text-[11px] font-semibold text-white opacity-0 transition-opacity group-hover:opacity-100">
                        <ZoomIn className="h-3 w-3" />
                        放大
                      </span>
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Footer: Judicial Yuan Online & PDF links */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-6 py-4">
          <span className="text-xs text-slate-500">
            {isDirectFjudJudgmentUrl(citation.fjudUrl)
              ? "來源：司法院裁判書查詢系統（已定位直連）"
              : "尚無精準裁判書 ID，可複製案號至司法院查詢"}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            {citation.localSlug && (
              <Link
                href={`/cases/${citation.localSlug}`}
                onClick={onClose}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-semibold text-white shadow-xs hover:bg-indigo-700 transition-colors"
              >
                <GitFork className="h-4 w-4" />
                檢視本站圖譜
              </Link>
            )}
            {!isDirectFjudJudgmentUrl(citation.fjudUrl) && (
              <button
                type="button"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(citation.caseNumber);
                    setCopied(true);
                    setTimeout(() => setCopied(false), 2000);
                  } catch {
                    // ignore clipboard failure
                  }
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-sm font-semibold text-slate-700 shadow-xs hover:bg-slate-100 transition-colors"
              >
                {copied ? (
                  <>
                    <Check className="h-4 w-4 text-emerald-600" />
                    已複製案號
                  </>
                ) : (
                  <>
                    <Copy className="h-4 w-4" />
                    複製案號
                  </>
                )}
              </button>
            )}
            <a
              href={citation.fjudUrl || "https://judgment.judicial.gov.tw/FJUD/default.aspx"}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 shadow-xs hover:bg-slate-100 transition-colors"
            >
              <ExternalLink className="h-4 w-4" />
              {isDirectFjudJudgmentUrl(citation.fjudUrl)
                ? "司法院線上閱讀"
                : "前往司法院系統查詢"}
            </a>
            {citation.fjudPdfUrl && (
              <a
                href={citation.fjudPdfUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 px-4 py-2 text-sm font-semibold text-white shadow-xs hover:bg-rose-700 transition-colors"
              >
                <FileText className="h-4 w-4" />
                線上 PDF 閱讀
              </a>
            )}
          </div>
        </div>
      </div>

      {/* Zoom Lightbox */}
      {zoomedImg && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/80 p-4"
          onClick={(e) => {
            e.stopPropagation();
            setZoomedImg(null);
          }}
        >
          <div
            className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
              <div className="text-sm font-bold text-slate-900">
                {zoomedImg.title}
                {zoomedImg.page ? ` ｜ 司法院 PDF 第 ${zoomedImg.page} 頁` : ""}
              </div>
              <button
                type="button"
                onClick={() => setZoomedImg(null)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                aria-label="關閉放大檢視"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="overflow-auto bg-slate-100 p-4">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={zoomedImg.src}
                alt={zoomedImg.title}
                className="mx-auto max-w-full rounded-lg border border-slate-200 bg-white shadow-sm"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
