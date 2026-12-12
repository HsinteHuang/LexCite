"use client";

import { useEffect, useState } from "react";
import { Image as ImageIcon, X, ZoomIn } from "lucide-react";

const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH || "";

export function withBasePath(src: string): string {
  if (src.startsWith("http://") || src.startsWith("https://")) return src;
  return `${BASE_PATH}${src.startsWith("/") ? src : `/${src}`}`;
}

export function HighlightImageThumb({
  src,
  title,
  page,
}: {
  src: string;
  title: string;
  page?: number;
}) {
  const [zoomed, setZoomed] = useState(false);

  useEffect(() => {
    if (!zoomed) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setZoomed(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [zoomed]);

  const resolvedSrc = withBasePath(src);

  return (
    <div className="pt-1.5 space-y-1.5">
      <div className="flex items-center justify-between text-[11px] font-semibold text-slate-600">
        <span className="inline-flex items-center gap-1">
          <ImageIcon className="h-3.5 w-3.5 text-indigo-600" />
          判決書畫重點截圖
          {page ? `（第 ${page} 頁）` : ""}
        </span>
        <span className="text-slate-400">點擊可放大</span>
      </div>
      <button
        type="button"
        onClick={() => setZoomed(true)}
        className="group relative block w-full max-w-xl cursor-zoom-in overflow-hidden rounded-lg border border-slate-200 bg-white"
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={resolvedSrc}
          alt={title}
          className="w-full object-contain"
        />
        <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-slate-900/75 px-2 py-1 text-[11px] font-semibold text-white opacity-0 transition-opacity group-hover:opacity-100">
          <ZoomIn className="h-3 w-3" />
          放大
        </span>
      </button>

      {zoomed && (
        <div
          className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-950/80 p-4"
          onClick={() => setZoomed(false)}
          role="dialog"
          aria-modal="true"
        >
          <div
            className="flex max-h-[92vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3">
              <div className="text-sm font-bold text-slate-900">
                {title}
                {page ? ` ｜ 司法院 PDF 第 ${page} 頁` : ""}
              </div>
              <button
                type="button"
                onClick={() => setZoomed(false)}
                className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
                aria-label="關閉放大檢視"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="overflow-auto bg-slate-100 p-4">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={resolvedSrc}
                alt={title}
                className="mx-auto max-w-full rounded-lg border border-slate-200 bg-white shadow-sm"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
