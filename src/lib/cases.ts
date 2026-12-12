import fs from "node:fs";
import path from "node:path";
import type { JudgmentCase } from "@/types/judgment";

const CASES_DIR = path.join(process.cwd(), "src", "data", "cases");

export function getAllCases(): JudgmentCase[] {
  if (!fs.existsSync(CASES_DIR)) {
    return [];
  }
  const files = fs.readdirSync(CASES_DIR).filter((f) => f.endsWith(".json"));
  const cases = files.map((file) => {
    const raw = fs.readFileSync(path.join(CASES_DIR, file), "utf-8");
    return JSON.parse(raw) as JudgmentCase;
  });
  return cases.sort((a, b) => b.judgmentDate.localeCompare(a.judgmentDate));
}

export function getCaseBySlug(slug: string): JudgmentCase | undefined {
  const decoded = decodeURIComponent(slug);
  return getAllCases().find((c) => c.slug === decoded || c.slug === slug);
}
