export type StanceType =
  | "aligned"
  | "partial"
  | "indirect_lower"
  | "lower_affirmed"
  | "not_found"
  | "unverified";

export type CitationType =
  | "procedural"
  | "doctrine"
  | "fact"
  | "record"
  | "unknown";

export type FactSupportType =
  | "supported"
  | "partial"
  | "not_supported"
  | "unverified";

export type FidelityType = "full" | "partial" | "not_found" | "unverified";

export type AttributionType = "sc_own" | "lower_affirmed" | "obiter" | "unknown";

export interface CitationOccurrence {
  section: string;
  excerpt: string;
  stance: StanceType;
  highlightImage?: string;
  highlightPage?: number;
}

export interface CitedJudgment {
  id: string; // e.g., "TPSM,112,台上,1663" or unique slug if exact FJUD id is unknown
  fjudId?: string; // resolved 6-part FJUD id, e.g., "TPSM,112,台上,1663,20231109,1"
  localSlug?: string; // slug of the cited judgment if it also exists in LexCite
  caseNumber: string; // e.g., "最高法院 112 年度台上字第 1663 號"
  rocDate?: string; // e.g., "民國 113 年 03 月 12 日"
  court: string;
  caseCategory: string; // e.g., "刑事判決" | "民事判決" | "刑事判例"
  primaryStance: StanceType;
  citationType?: CitationType;
  factSupport?: FactSupportType | null;
  fidelity?: FidelityType | null;
  attribution?: AttributionType | null;
  missingClauses?: string[];
  omittedText?: string | null;
  sourceLocation?: string;
  summary: string;
  relatedIssue?: string;
  relatedArgument?: string;
  occurrences: CitationOccurrence[];
  fjudUrl: string;
  fjudPdfUrl: string | null; // null if no electronic PDF exists on FJUD
}

export interface JudgmentCase {
  slug: string; // URL-safe slug for static page route, e.g., "TPDM-114-訴-51-20260416-2"
  fjudId: string; // e.g., "TPDM,114,訴,51,20260416,2"
  title: string; // e.g., "臺灣臺北地方法院 114 年度訴字第 51 號刑事判決"
  court: string;
  caseNumber: string;
  caseType: string; // e.g., "刑事"
  cause: string; // 案由 e.g., "過失致死等"
  judgmentDate: string; // e.g., "2026-04-16"
  rocDate: string; // e.g., "民國 115 年 04 月 16 日"
  fjudUrl: string;
  fjudPdfUrl: string | null;
  overview: string;
  issues?: string[];
  arguments?: {
    label: string;
    content: string;
    statutes?: string[];
  }[];
  reasoning?: {
    section: string;
    summary: string;
    highlightImage?: string;
    highlightPage?: number;
  }[];
  reasoningHighlights?: {
    title: string;
    caption: string;
    page: number;
    image: string;
  }[];
  stats: {
    totalCitations: number;
    alignedCount: number;
    partialCount: number;
    indirectLowerCount: number;
    lowerAffirmedCount?: number;
    notFoundCount?: number;
    unverifiedCount?: number;
    fidelityCounts?: Partial<Record<FidelityType, number>>;
    attributionCounts?: Partial<Record<AttributionType, number>>;
  };
  citations: CitedJudgment[];
}
