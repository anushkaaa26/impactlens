"use client";

import React from "react";
import type { ImpactGraphNode } from "@/types/impactlens";

interface ReasoningInspectorProps {
  node: ImpactGraphNode | null;
  fallbackFullSuite: boolean;
  fallbackReason: string | null;
}

const REASON_LABELS: Record<string, { label: string; cls: string }> = {
  dynamic_cov: {
    label: "dynamic_cov (observed runtime .coverage hit)",
    cls: "border-amber-300 bg-amber-50 text-amber-900",
  },
  static_fallback: {
    label: "static_fallback (AST call/inherit/import graph)",
    cls: "border-blue-300 bg-blue-50 text-blue-900",
  },
  risk_sample: {
    label: "risk_sample (5% / min-15 deterministic safety net)",
    cls: "border-purple-300 bg-purple-50 text-purple-900",
  },
  full_suite_fallback: {
    label: "full_suite_fallback (safety fallback triggered)",
    cls: "border-red-300 bg-red-50 text-red-900",
  },
};

export function ReasoningInspector({
  node,
  fallbackFullSuite,
  fallbackReason,
}: ReasoningInspectorProps) {
  const pathTokens = node?.shortest_path
    ? node.shortest_path.split(" ← ").map((t) => t.trim())
    : [];

  const reasonBadge = node?.selection_reason
    ? REASON_LABELS[node.selection_reason] ?? {
        label: node.selection_reason,
        cls: "border-neutral-300 bg-neutral-100 text-neutral-800",
      }
    : null;

  return (
    <aside className="flex flex-col border border-neutral-200 bg-white">
      <div className="border-b border-neutral-200 px-5 py-3.5">
        <h2 className="text-sm font-semibold tracking-tight text-neutral-950">
          Reasoning Path Inspector
        </h2>
        <p className="font-mono text-[11px] text-neutral-500">
          Exact deterministic provenance for selected symbol or test
        </p>
      </div>

      {!node ? (
        <div className="flex flex-1 items-center justify-center p-8 text-center font-mono text-xs text-neutral-500">
          Select any node in the Impact Graph to inspect its reasoning chain.
        </div>
      ) : (
        <div className="flex flex-1 flex-col gap-4 p-5">
          {/* Identity */}
          <div className="border border-neutral-200 bg-neutral-50 p-3.5">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                  Symbol ID ({node.kind})
                </div>
                <div className="mt-0.5 break-all font-mono text-xs font-semibold text-neutral-950">
                  {node.id}
                </div>
              </div>
              {node.line_span && (
                <span className="shrink-0 border border-neutral-300 bg-white px-2 py-0.5 font-mono text-[10px] text-neutral-700">
                  {node.line_span}
                </span>
              )}
            </div>
            <div className="mt-2 font-mono text-[11px] text-neutral-600">
              File: <span className="text-neutral-900">{node.file}</span>
            </div>
          </div>

          {/* Classification & Selection Reason */}
          <div className="grid grid-cols-1 gap-3">
            <div>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                Change Classification
              </div>
              <div className="inline-flex border border-neutral-300 bg-white px-2.5 py-1 font-mono text-xs text-neutral-900">
                {node.change_type ? node.change_type : node.category === "pruned" ? "unaffected (pruned)" : "transitive_dependent"}
              </div>
            </div>

            <div>
              <div className="mb-1 font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                Selection Reason
              </div>
              {reasonBadge ? (
                <div className={`border px-2.5 py-1.5 font-mono text-xs ${reasonBadge.cls}`}>
                  {reasonBadge.label}
                </div>
              ) : (
                <div className="border border-neutral-200 bg-neutral-50 px-2.5 py-1.5 font-mono text-xs text-neutral-600">
                  {node.category === "changed"
                    ? "Root modified symbol (BFS seed)"
                    : node.category === "intermediate"
                      ? "Intermediate graph hop"
                      : "Pruned — zero static or dynamic path from diff"}
                </div>
              )}
            </div>
          </div>

          {/* Shortest Path Breadcrumbs */}
          <div>
            <div className="mb-1.5 flex items-center justify-between">
              <span className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                Shortest Reasoning Path
              </span>
              <span className="font-mono text-[11px] text-neutral-600">
                {typeof node.distance === "number" ? `${node.distance} hop(s)` : "non-graph / skipped"}
              </span>
            </div>

            {pathTokens.length > 0 ? (
              <div className="border border-neutral-200 bg-neutral-950 p-3 font-mono text-xs text-neutral-100">
                <div className="flex flex-wrap items-center gap-1.5">
                  {pathTokens.map((tok, i) => (
                    <React.Fragment key={`${tok}-${i}`}>
                      {i > 0 && <span className="text-neutral-400">←</span>}
                      <span
                        className={`rounded-sm px-1.5 py-0.5 ${
                          i === 0
                            ? "bg-red-950 text-red-200 border border-red-700/60"
                            : i === pathTokens.length - 1
                              ? "bg-neutral-800 text-white border border-neutral-600"
                              : "bg-neutral-900 text-neutral-200 border border-neutral-700"
                        }`}
                      >
                        {tok}
                      </span>
                    </React.Fragment>
                  ))}
                </div>
              </div>
            ) : (
              <div className="border border-dashed border-neutral-300 bg-neutral-50 p-3 font-mono text-xs text-neutral-500">
                No dependency path from modified symbols. Test safely pruned.
              </div>
            )}
          </div>

          {/* Historical Metrics */}
          <div className="mt-auto grid grid-cols-2 gap-3 border-t border-neutral-100 pt-3">
            <div className="border border-neutral-200 p-2.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                Hist. Fail Count
              </div>
              <div className="mt-0.5 font-mono text-base font-semibold tabular-nums text-neutral-950">
                {node.fail_count ?? 0}
              </div>
            </div>
            <div className="border border-neutral-200 p-2.5">
              <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
                Avg Duration
              </div>
              <div className="mt-0.5 font-mono text-base font-semibold tabular-nums text-neutral-950">
                {typeof node.avg_duration_ms === "number"
                  ? `${node.avg_duration_ms.toFixed(1)} ms`
                  : "—"}
              </div>
            </div>
          </div>

          {fallbackFullSuite && fallbackReason && (
            <div className="border border-red-200 bg-red-50 p-2.5 font-mono text-[11px] text-red-800">
              Fallback Trigger: {fallbackReason}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
