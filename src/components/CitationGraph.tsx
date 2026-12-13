"use client";

import { useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  Handle,
  Position,
  type Node,
  type Edge,
  type NodeProps,
} from "@xyflow/react";
import type { CitedJudgment, JudgmentCase, StanceType } from "@/types/judgment";
import { STANCE_META, StanceBadge } from "./StanceBadge";
import { CitationModal } from "./CitationModal";

type RootNodeData = {
  caseNumber: string;
  rocDate: string;
  court: string;
  cause: string;
};

type ArgumentNodeData = {
  label: string;
  content: string;
  statutes?: string[];
  citationCount: number;
};

type CitationNodeData = {
  citation: CitedJudgment;
  onSelect: (citation: CitedJudgment) => void;
};

function RootJudgmentNode({ data }: NodeProps<Node<RootNodeData>>) {
  return (
    <div className="w-72 rounded-2xl border-2 border-slate-900 bg-slate-900 px-5 py-4 text-white shadow-lg">
      <div className="text-xs font-semibold uppercase tracking-wider text-indigo-300">
        本案判決（第 0 層）
      </div>
      <div className="mt-1 text-base font-bold leading-snug">
        {data.court}
      </div>
      <div className="text-base font-semibold text-slate-200">
        {data.caseNumber}
      </div>
      <div className="mt-1 text-xs text-slate-300">
        {data.rocDate}
      </div>
      <div className="mt-2 inline-block rounded bg-slate-800 px-2.5 py-0.5 text-xs text-slate-300">
        案由：{data.cause}
      </div>
      <Handle
        type="source"
        position={Position.Right}
        className="!h-3.5 !w-3.5 !bg-indigo-400 !border-2 !border-white"
      />
    </div>
  );
}

function ArgumentNode({ data }: NodeProps<Node<ArgumentNodeData>>) {
  return (
    <div className="w-80 rounded-2xl border-2 border-indigo-500 bg-indigo-50/90 p-4 text-left shadow-md">
      <Handle
        type="target"
        position={Position.Left}
        className="!h-3 !w-3 !bg-indigo-500 !border-2 !border-white"
      />
      <div className="flex items-center justify-between gap-2">
        <span className="rounded-full bg-indigo-600 px-2.5 py-0.5 text-[11px] font-bold text-white">
          論點（第 1 層）
        </span>
        <span className="text-[11px] font-semibold text-indigo-700">
          引用 {data.citationCount} 件
        </span>
      </div>
      <div className="mt-2 text-sm font-bold leading-snug text-slate-900">
        {data.label}
      </div>
      <p className="mt-1 line-clamp-3 text-xs leading-relaxed text-slate-600">
        {data.content}
      </p>
      {data.statutes && data.statutes.length > 0 && (
        <div className="mt-2.5 flex flex-wrap gap-1">
          {data.statutes.map((st, idx) => (
            <span
              key={idx}
              className="rounded-md border border-indigo-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-indigo-800"
            >
              {st}
            </span>
          ))}
        </div>
      )}
      <Handle
        type="source"
        position={Position.Right}
        className="!h-3 !w-3 !bg-indigo-500 !border-2 !border-white"
      />
    </div>
  );
}

function CitedJudgmentNode({ data }: NodeProps<Node<CitationNodeData>>) {
  const { citation, onSelect } = data;
  const meta = STANCE_META[citation.primaryStance];

  return (
    <button
      type="button"
      onClick={() => onSelect(citation)}
      className={`w-96 cursor-pointer rounded-xl border-2 bg-white p-4 text-left shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-md ${meta.borderClass}`}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!h-3 !w-3 !bg-slate-400 !border-2 !border-white"
      />
      <div className="flex items-center justify-between gap-2">
        <StanceBadge
          stance={citation.primaryStance}
          attribution={citation.attribution}
          fidelity={citation.fidelity}
          citationType={citation.citationType}
          factSupport={citation.factSupport}
        />
        {citation.occurrences.length > 1 && (
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-600">
            引用 {citation.occurrences.length} 處
          </span>
        )}
      </div>
      <div className="mt-2 text-base font-bold leading-snug text-slate-900">
        {citation.caseNumber}
      </div>
      {citation.rocDate && (
        <div className="mt-0.5 text-xs font-medium text-slate-500">
          判決日期：{citation.rocDate}
        </div>
      )}
      <div className="mt-1 line-clamp-2 text-xs leading-relaxed text-slate-500">
        {citation.summary}
      </div>
      <div className="mt-3 flex items-center justify-between text-xs font-semibold text-indigo-600">
        <span>點擊檢視引用內容 →</span>
        {citation.fjudPdfUrl && (
          <span className="rounded bg-rose-50 px-1.5 py-0.5 text-[11px] font-semibold text-rose-600">
            PDF
          </span>
        )}
      </div>
    </button>
  );
}

const nodeTypes = {
  rootJudgment: RootJudgmentNode,
  argumentNode: ArgumentNode,
  citedJudgment: CitedJudgmentNode,
};

function matchArgumentIndex(
  citation: CitedJudgment,
  args: NonNullable<JudgmentCase["arguments"]>
): number {
  const rel = citation.relatedArgument?.trim() ?? "";
  if (!rel || args.length === 0) return 0;

  const exactIdx = args.findIndex((a) => a.label === rel);
  if (exactIdx !== -1) return exactIdx;

  const relPrefix = rel.split("｜")[0].trim();
  const prefixIdx = args.findIndex(
    (a) => a.label.split("｜")[0].trim() === relPrefix
  );
  return prefixIdx !== -1 ? prefixIdx : 0;
}

export function CitationGraph({ judgment }: { judgment: JudgmentCase }) {
  const [filter, setFilter] = useState<"all" | StanceType>("all");
  const [selectedCitation, setSelectedCitation] =
    useState<CitedJudgment | null>(null);

  const filteredCitations = useMemo(() => {
    if (filter === "all") return judgment.citations;
    return judgment.citations.filter((c) => c.primaryStance === filter);
  }, [judgment.citations, filter]);

  const canvasHeight = Math.max(720, filteredCitations.length * 210 + 100);

  const { nodes, edges } = useMemo(() => {
    const args = judgment.arguments ?? [];
    const rowHeight = 190;
    const groupGap = 36;

    // Group filtered citations under their corresponding argument index
    const groups = new Map<number, CitedJudgment[]>();
    if (args.length > 0) {
      for (const c of filteredCitations) {
        const argIdx = matchArgumentIndex(c, args);
        const list = groups.get(argIdx) ?? [];
        list.push(c);
        groups.set(argIdx, list);
      }
    }

    const allNodes: Node[] = [];
    const allEdges: Edge[] = [];

    if (args.length === 0) {
      // Fallback 2-column layout if a case has no arguments defined
      const totalHeight = Math.max(1, filteredCitations.length) * rowHeight;
      const rootY = Math.max(20, totalHeight / 2 - 80);

      allNodes.push({
        id: "root",
        type: "rootJudgment",
        position: { x: 20, y: rootY },
        data: {
          caseNumber: judgment.caseNumber,
          rocDate: judgment.rocDate,
          court: judgment.court,
          cause: judgment.cause,
        },
        draggable: false,
      });

      filteredCitations.forEach((citation, index) => {
        allNodes.push({
          id: `cite-${citation.id}`,
          type: "citedJudgment",
          position: { x: 400, y: 20 + index * rowHeight },
          data: { citation, onSelect: setSelectedCitation },
          draggable: false,
        });
        allEdges.push({
          id: `edge-root-${citation.id}`,
          source: "root",
          target: `cite-${citation.id}`,
          type: "default",
          animated: citation.primaryStance === "aligned",
          style: {
            stroke: STANCE_META[citation.primaryStance].edgeColor,
            strokeWidth: 2.5,
          },
        });
      });

      return { nodes: allNodes, edges: allEdges };
    }

    // 3-column layout: Root (x: 20) -> Arguments (x: 370) -> Cited Judgments (x: 760)
    let currentY = 20;
    const argYs: number[] = [];

    args.forEach((arg, argIdx) => {
      const groupCitations = groups.get(argIdx) ?? [];
      if (groupCitations.length === 0) return;

      const groupStartY = currentY;
      groupCitations.forEach((citation) => {
        allNodes.push({
          id: `cite-${citation.id}`,
          type: "citedJudgment",
          position: { x: 760, y: currentY },
          data: { citation, onSelect: setSelectedCitation },
          draggable: false,
        });

        allEdges.push({
          id: `edge-arg-${argIdx}-cite-${citation.id}`,
          source: `arg-${argIdx}`,
          target: `cite-${citation.id}`,
          type: "default",
          animated: citation.primaryStance === "aligned",
          style: {
            stroke: STANCE_META[citation.primaryStance].edgeColor,
            strokeWidth: 2.5,
          },
        });

        currentY += rowHeight;
      });

      const groupEndY = currentY - rowHeight;
      const argCenterY = (groupStartY + groupEndY) / 2;
      argYs.push(argCenterY);

      allNodes.push({
        id: `arg-${argIdx}`,
        type: "argumentNode",
        position: { x: 370, y: argCenterY },
        data: {
          label: arg.label,
          content: arg.content,
          statutes: arg.statutes,
          citationCount: groupCitations.length,
        },
        draggable: false,
      });

      allEdges.push({
        id: `edge-root-arg-${argIdx}`,
        source: "root",
        target: `arg-${argIdx}`,
        type: "default",
        style: {
          stroke: "#6366f1",
          strokeWidth: 2.5,
        },
      });

      currentY += groupGap;
    });

    const rootY =
      argYs.length > 0 ? (argYs[0] + argYs[argYs.length - 1]) / 2 : 120;

    allNodes.unshift({
      id: "root",
      type: "rootJudgment",
      position: { x: 20, y: rootY },
      data: {
        caseNumber: judgment.caseNumber,
        rocDate: judgment.rocDate,
        court: judgment.court,
        cause: judgment.cause,
      },
      draggable: false,
    });

    return { nodes: allNodes, edges: allEdges };
  }, [judgment, filteredCitations]);

  return (
    <div className="space-y-4">
      {/* Filter Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          {[
            { key: "all" as const, label: `全部 (${judgment.citations.length})` },
            { key: "aligned" as const, label: `見解相符 (${judgment.stats.alignedCount})` },
            { key: "partial" as const, label: `部分支持 (${judgment.stats.partialCount})` },
            {
              key: "indirect_lower" as const,
              label: `原審見解 (${judgment.stats.indirectLowerCount})`,
            },
            ...(judgment.stats.lowerAffirmedCount
              ? [
                  {
                    key: "lower_affirmed" as const,
                    label: `原審見解（維持） (${judgment.stats.lowerAffirmedCount})`,
                  },
                ]
              : []),
            ...(judgment.stats.notFoundCount
              ? [
                  {
                    key: "not_found" as const,
                    label: `原文找不到 (${judgment.stats.notFoundCount})`,
                  },
                ]
              : []),
            ...(judgment.stats.unverifiedCount
              ? [
                  {
                    key: "unverified" as const,
                    label: `未核對 (${judgment.stats.unverifiedCount})`,
                  },
                ]
              : []),
          ].map((item) => {
            const active = filter === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setFilter(item.key)}
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                  active
                    ? "bg-slate-900 text-white shadow-xs"
                    : "border border-slate-200 bg-white text-slate-700 hover:bg-slate-100"
                }`}
              >
                {item.label}
              </button>
            );
          })}
        </div>
        <p className="text-xs text-slate-500">
          架構：本案判決 → 論點（含法條）→ 引用判決書 ｜ 點擊右側判決節點檢視全文與司法院連結
        </p>
      </div>

      {/* React Flow Canvas */}
      <div
        style={{ height: `${canvasHeight}px` }}
        className="w-full overflow-hidden rounded-2xl border border-slate-200 bg-slate-50 shadow-inner"
      >
        <ReactFlow
          key={filter}
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.05 }}
          minZoom={0.35}
          maxZoom={2.5}
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={20} size={1} color="#cbd5e1" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>

      {/* Modal */}
      <CitationModal
        citation={selectedCitation}
        onClose={() => setSelectedCitation(null)}
      />
    </div>
  );
}
