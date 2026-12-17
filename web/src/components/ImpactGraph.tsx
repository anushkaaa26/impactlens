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
    border: "#C4000A",
    text: "#7F1D1D",
    dot: "#C4000A",
    badge: "CHANGED",
    label: "Changed code",
  },
  intermediate: {
    bg: "#FFFFFF",
    border: "#525252",
    text: "#171717",
    dot: "#404040",
    badge: "CALLER",
    label: "Intermediate caller",
  },
  dynamic_cov: {
    bg: "#FFFBEB",
    border: "#D97706",
    text: "#78350F",
    dot: "#D97706",
    badge: "DYNAMIC",
    label: "Dynamic coverage hit",
  },
  static_fallback: {
    bg: "#EFF6FF",
    border: "#2563EB",
    text: "#1E3A8A",
    dot: "#2563EB",
    badge: "STATIC",
    label: "Static AST fallback",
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
    badge: "SKIPPED",
    label: "Safely skipped",
  },
};

function truncateText(text: string, maxLen: number): string {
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
    <section className="flex flex-col rounded-2xl border border-neutral-200 bg-white overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-neutral-100 px-6 py-4">
        <div>
          <h2 className="text-base font-bold text-neutral-900">
            Interactive Impact Graph
          </h2>
          <p className="mt-0.5 text-xs text-neutral-500">
            How code changes reach tests across AST calls and dynamic coverage (depth {bfsDepthUsed}
            {hasSignatureChange ? ", broadened for signature change" : ""})
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-neutral-200 bg-neutral-50 p-1 text-xs font-medium">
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
              className={`rounded-md px-3 py-1 transition-all ${
                filterMode === tab.id
                  ? "bg-[#C4000A] text-white shadow-sm"
                  : "text-neutral-600 hover:text-neutral-900"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-b border-neutral-100 bg-[#FDF1EC]/50 px-6 py-2.5 text-xs">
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
            <div key={cat} className="flex items-center gap-2 text-neutral-700">
              <span
                className="inline-block h-2.5 w-2.5 rounded-full border"
                style={{ backgroundColor: st.dot, borderColor: st.border }}
              />
              <span>{st.label}</span>
            </div>
          );
        })}
      </div>

      {/* Directed SVG DAG */}
      <div className="overflow-x-auto bg-[#FAFAFA] p-4">
        <svg
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="h-auto w-full min-w-[540px] select-none"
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

          {/* Column Headers */}
          {layout.columns.map((col) => (
            <g key={col.index}>
              <text
                x={col.x}
                y={26}
                fill="#525252"
                fontSize="11.5"
                fontWeight="600"
              >
                {col.title}
              </text>
              <line
                x1={col.x}
                y1={35}
                x2={col.x + 256}
                y2={35}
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
                style={{ opacity: dimmed ? 0.2 : 1, transition: "opacity 150ms ease" }}
              >
                <path
                  d={edge.pathD}
                  fill="none"
                  stroke={strokeColor}
                  strokeWidth={edge.isHighlighted ? 2.4 : 1.5}
                  strokeDasharray={isDyn ? "5 3" : undefined}
                  markerEnd={markerId}
                />
                {(edge.isHighlighted || hoveredEdgeId === edge.id) && (
                  <g transform={`translate(${edge.labelX}, ${edge.labelY})`}>
                    <rect
                      x={-38}
                      y={-10}
                      width={76}
                      height={20}
                      rx={6}
                      fill="#FFFFFF"
                      stroke={strokeColor}
                      strokeWidth={1.1}
                    />
                    <text
                      x={0}
                      y={3.5}
                      textAnchor="middle"
                      fontSize="9.5"
                      fontWeight="600"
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
                  rx={10}
                  fill={st.bg}
                  stroke={isSelected ? "#171717" : st.border}
                  strokeWidth={isSelected ? 2.4 : 1.3}
                />
                {/* Top Row: Cleanly bounded node title + spacious micro-pill */}
                <text
                  x={14}
                  y={25}
                  fontSize="12"
                  fontWeight="700"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                  fill={st.text}
                >
                  {truncateText(node.label, 19)}
                </text>

                <rect
                  x={node.width - 74}
                  y={10}
                  width={62}
                  height={19}
                  rx={5}
                  fill="#FFFFFF"
                  stroke={st.border}
                  strokeOpacity={0.55}
                />
                <text
                  x={node.width - 43}
                  y={22.5}
                  textAnchor="middle"
                  fontSize="9"
                  fontWeight="700"
                  fill={st.text}
                >
                  {st.badge}
                </text>

                {/* Bottom Row: File path + hop indicator */}
                <text
                  x={14}
                  y={47}
                  fontSize="10.5"
                  fontFamily="ui-monospace, SFMono-Regular, monospace"
                  fill="#525252"
                >
                  {truncateText(node.file, 26)}
                </text>

                {typeof node.distance === "number" && (
                  <text
                    x={node.width - 13}
                    y={47}
                    textAnchor="end"
                    fontSize="10.5"
                    fontWeight="600"
                    fill="#525252"
                  >
                    {node.distance} {node.distance === 1 ? "hop" : "hops"}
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
