import type { Metadata } from "next";
import Link from "next/link";
import { Scale } from "lucide-react";
import "./globals.css";

export const metadata: Metadata = {
  title: "LexCite | 台灣司法判決書引用脈絡與見解立場圖譜",
  description: "解析台灣司法裁判書引用關係，視覺化呈現見解相符、部分支持與原審見解的階層脈絡。",
  robots: {
    index: false,
    follow: false,
    googleBot: {
      index: false,
      follow: false,
    },
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-Hant">
      <body className="min-h-screen flex flex-col antialiased bg-slate-50 text-slate-900">
        <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/90 backdrop-blur">
          <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3 sm:px-6">
            <Link href="/" className="flex items-center gap-2.5 group">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-slate-900 text-white shadow-sm group-hover:bg-indigo-600 transition-colors">
                <Scale className="h-5 w-5" />
              </div>
              <div>
                <span className="text-lg font-bold tracking-tight text-slate-900">
                  LexCite
                </span>
                <span className="ml-2 hidden text-xs font-medium text-slate-500 sm:inline">
                  司法判決書引用脈絡圖譜
                </span>
              </div>
            </Link>
            <nav className="flex items-center gap-4 text-sm font-medium text-slate-600">
              <Link href="/" className="hover:text-slate-900 transition-colors">
                案件總覽
              </Link>
              <a
                href="https://judgment.judicial.gov.tw/"
                target="_blank"
                rel="noopener noreferrer"
                className="rounded-md border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 transition-colors"
              >
                司法院裁判書系統 ↗
              </a>
            </nav>
          </div>
        </header>

        <main className="flex-1">{children}</main>

        <footer className="border-t border-slate-200 bg-white py-5 text-center text-xs text-slate-500">
          <div className="mx-auto max-w-7xl px-4">
            LexCite — 靜態裁判書引用分析與階層視覺化平台 ｜ 所有原文與 PDF 連結均指向司法院裁判書查詢系統
          </div>
        </footer>
      </body>
    </html>
  );
}
