"use client";

import React, { useMemo, useState } from "react";
import { computeDagLayout } from "@/lib/graphLayout";
import type { ImpactGraphEdge, ImpactGraphNode, NodeCategory } from "@/types/impactlens";

interface ImpactGraphProps {
  nodes: ImpactGraphNode[];
  edges: ImpactGraphEdge[];
  selectedNodeId: string | null;
  onSelectNode: (node: ImpactGraphNode) => void;
  bfsDepthUsed: number;
  hasSignatureChange: boolean;
}

const CATEGORY_STYLE: Record<
  NodeCategory,
  {
    bg: string;
    border: string;
    text: string;
    dot: string;
    badge: string;
    label: string;
  }
> = {
  changed: {
    bg: "#FEF2F2",
    border: "#DC2626",
    text: "#7F1D1D",
    dot: "#DC2626",
    badge: "CHANGED",
    label: "Changed symbols",
  },
  intermediate: {
    bg: "#FFFFFF",
    border: "#404040",
    text: "#171717",
    dot: "#525252",
    badge: "CALLER",
    label: "Intermediate callers",
  },
  dynamic_cov: {
    bg: "#FFFBEB",
    border: "#D97706",
    text: "#78350F",
    dot: "#D97706",
    badge: "DYNAMIC",
    label: "Direct dynamic hits",
  },
  static_fallback: {
    bg: "#EFF6FF",
    border: "#2563EB",
    text: "#1E3A8A",
    dot: "#2563EB",
    badge: "STATIC",
    label: "Static-only fallback",
  },
  risk_sample: {
    bg: "#F5F3FF",
    border: "#7C3AED",
    text: "#4C1D95",
    dot: "#7C3AED",
    badge: "RISK 5%",
    label: "Risk-sample safety net",
  },
  full_suite_fallback: {
    bg: "#FEF2F2",
    border: "#B91C1C",
    text: "#7F1D1D",
    dot: "#B91C1C",
    badge: "FALLBACK",
    label: "Full-suite fallback",
  },
  pruned: {
    bg: "#F5F5F5",
    border: "#D4D4D4",
    text: "#737373",
    dot: "#A3A3A3",
    badge: "PRUNED",
    label: "Pruned / skipped",
  },
};

function truncateMiddle(text: string, maxLen: number): string {
  if (text.length <= maxLen) return text;
  return text.slice(0, maxLen - 1) + "…";
}

export function ImpactGraph({
  nodes,
  edges,
  selectedNodeId,
  onSelectNode,
  bfsDepthUsed,
  hasSignatureChange,
}: ImpactGraphProps) {
  const [filterMode, setFilterMode] = useState<"all" | "selected" | "dynamic_only">("all");
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null);

  const layout = useMemo(
    () => computeDagLayout(nodes, edges, selectedNodeId, filterMode),
    [nodes, edges, selectedNodeId, filterMode]
  );

  const anyEdgeHighlighted = layout.edges.some((e) => e.isHighlighted);

  return (
    <section className="flex flex-col border border-neutral-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-200 px-5 py-3.5">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-neutral-950">
            Interactive Impact Graph
          </h2>
          <p className="font-mono text-[11px] text-neutral-500">
            Directed static + dynamic reverse-BFS DAG · depth={bfsDepthUsed}
            {hasSignatureChange ? " (signature broadened ≥ 2)" : ""} · click any node to trace path
          </p>
        </div>

        <div className="inline-flex border border-neutral-200 bg-neutral-50 p-0.5 font-mono text-[11px]">
          {(
            [
              { id: "all", label: "All Nodes" },
              { id: "selected", label: "Impacted Only" },
              { id: "dynamic_only", label: "Dynamic Hits" },
            ] as const
          ).map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilterMode(tab.id)}
              className={`px-2.5 py-1 transition-colors ${
                filterMode === tab.id
                  ? "bg-neutral-900 text-white"
                  : "text-neutral-600 hover:text-neutral-950"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Legend bar */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-neutral-100 bg-neutral-50/70 px-5 py-2.5 text-[11px]">
        {(
          [
            "changed",
            "dynamic_cov",
            "static_fallback",
            "risk_sample",
            "pruned",
          ] as NodeCategory[]
        ).map((cat) => {
          const st = CATEGORY_STYLE[cat];
          return (
            <div key={cat} className="flex items-center gap-1.5 font-mono text-neutral-700">
              <span
                className="inline-block h-2.5 w-2.5 border"
                style={{ backgroundColor: st.bg, borderColor: st.border }}
              />
              <span>{st.label}</span>
            </div>
          );
        })}
      </div>

      {/* Directed SVG DAG */}
      <div className="overflow-x-auto bg-[#FCFCFC] p-3">
        <svg
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="h-auto min-w-[740px] w-full select-none"
          role="img"
          aria-label="ImpactLens directed dependency graph"
        >
          <defs>
            <marker
              id="arrow-neutral"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#A3A3A3" />
            </marker>
            <marker
              id="arrow-dynamic"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#D97706" />
            </marker>
            <marker
              id="arrow-static"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 10 5 L 0 9 z" fill="#2563EB" />
            </marker>
          </defs>

          {/* Subtle Swiss grid columns */}
          {layout.columns.map((col) => (
            <g key={col.index}>
              <text
                x={col.x}
                y={26}
                fill="#737373"
                fontSize="10"
                fontFamily="ui-monospace, SFMono-Regular, monospace"
                letterSpacing="0.08em"
                fontWeight="600"
              >
                {col.title}
              </text>
              <line
                x1={col.x}
                y1={34}
                x2={col.x + 228}
                y2={34}
                stroke="#E5E5E5"
                strokeWidth="1"
              />
            </g>
          ))}

          {/* Edges */}
          {layout.edges.map((edge) => {
            const isDyn = edge.edge_type === "dynamic_cov";
            const dimmed = anyEdgeHighlighted && !edge.isHighlighted;
            const strokeColor = edge.isHighlighted
              ? isDyn
                ? "#D97706"
                : "#2563EB"
              : isDyn
                ? "#F59E0B"
                : "#A3A3A3";
            const markerId = edge.isHighlighted
              ? isDyn
                ? "url(#arrow-dynamic)"
                : "url(#arrow-static)"
              : "url(#arrow-neutral)";

            return (
              <g
                key={edge.id}
                onMouseEnter={() => setHoveredEdgeId(edge.id)}
                onMouseLeave={() => setHoveredEdgeId(null)}
                style={{ opacity: dimmed ? 0.22 : 1, transition: "opacity 150ms ease" }}
              >
                <path
                  d={edge.pathD}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={edge.isHighlighted ? 2.2 : 1.4}
                  strokeDasharray={isDyn ? "5 3" : undefined}
                  markerEnd={markerId}
                />
                {(edge.isHighlighted || hoveredEdgeId === edge.id) && (
                  <g transform={`translate(${edge.labelX}, ${edge.labelY})`}>
                    <rect
                      x={-34}
                      y={-9}
                      width={68}
                      height={18}
                      rx={2}
                      fill="#FFFFFF"
                      stroke={strokeColor}
                      strokeWidth={1}
                    />
                    <text
                      x={0}
                      y={3.5}
                      textAnchor="middle"
                      fontSize="9"
                      fontFamily="ui-monospace, SFMono-Regular, monospace"
                      fill={isDyn ? "#92400E" : "#1E40AF"}
                    >
                      {edge.edge_type}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {/* Nodes */}
          {layout.nodes.map((node) => {
            const st = CATEGORY_STYLE[node.category] ?? CATEGORY_STYLE.intermediate;
            const isSelected = selectedNodeId === node.id;

            return (
              <g
                key={node.id}
                transform={`translate(${node.x}, ${node.y})`}
                onClick={() => onSelectNode(node)}
                style={{ cursor: "pointer" }}
              >
                <rect
                  x={0}
                  y={0}
                  width={node.width}
                  height={node.height}
                  rx={2}
                  fill={st.bg}
                  stroke={isSelected ? "#0A0A0A" : st.border}
                  strokeWidth={isSelected ? 2.2 : 1.2}
                />
                {/* Left accent strip */}
                <rect x={0} y={0} width={4} height={node.height} fill={st.dot} />

                {/* Top row: label + category micro-badge */}
                <text
                  x={12}
                  y={21}
                  fontSize="12"
                  fontWeight="600"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                  fill={st.text}
                >
                  {truncateMiddle(node.label, 22)}
                </text>

                <rect
                  x={node.width - 62}
                  y={8}
                  width={54}
                  height={16}
                  rx={1.5}
                  fill="#FFFFFF"
                  stroke={st.border}
                  strokeOpacity={0.55}
                />
                <text
                  x={node.width - 35}
                  y={19}
                  textAnchor="middle"
                  fontSize="8.5"
                  fontWeight="600"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                  fill={st.text}
                >
                  {st.badge}
                </text>

                {/* Bottom row: file path + hop info */}
                <text
                  x={12}
                  y={42}
                  fontSize="10"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                  fill="#525252"
                >
                  {truncateMiddle(node.file, 26)}
                </text>

                {typeof node.distance === "number" && (
                  <text
                    x={node.width - 10}
                    y={42}
                    textAnchor="end"
                    fontSize="10"
                    fontFamily="ui-monospace, SFMono-Regular, monospace"
                    fill="#525252"
                  >
                    d={node.distance}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
    </section>
  );
}
