"use client";

import React from "react";
import type { ImpactGraphNode } from "@/types/impactlens";

interface ReasoningInspectorProps {
  node: ImpactGraphNode | null;
  fallbackFullSuite: boolean;
  fallbackReason: string | null;
}

const REASON_DETAILS: Record<
  string,
  { badge: string; title: string; explanation: string }
> = {
  dynamic_cov: {
    badge: "bg-amber-50 text-amber-900 border-amber-200",
    title: "Direct Dynamic Coverage Hit",
    explanation:
      "Observed directly executing the changed symbol during the latest coverage run.",
  },
  static_fallback: {
    badge: "bg-blue-50 text-blue-900 border-blue-200",
    title: "Static Call-Graph Match",
    explanation:
      "Reached by walking callers, imports, or fixtures backwards from the modified symbol.",
  },
  risk_sample: {
    badge: "bg-purple-50 text-purple-900 border-purple-200",
    title: "Safety-Net Risk Sample (5%)",
    explanation:
      "Included by deterministic risk sampling based on past failures, recent churn, and shared fixtures.",
  },
  full_suite_fallback: {
    badge: "bg-red-50 text-red-900 border-red-200",
    title: "Full-Suite Safety Fallback",
    explanation:
      "Selected because a module-level or configuration change could affect the whole suite.",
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

  const reasonInfo = node?.selection_reason
    ? REASON_DETAILS[node.selection_reason] ?? {
        badge: "bg-neutral-100 text-neutral-800 border-neutral-200",
        title: node.selection_reason,
        explanation: "Selected by ImpactLens rules.",
      }
    : null;

  return (
    <aside className="flex h-full flex-col rounded-2xl border border-neutral-200 bg-white overflow-hidden">
      <div className="border-b border-neutral-100 px-6 py-4">
        <h2 className="text-base font-bold text-neutral-900">
          Reasoning Path Inspector
        </h2>
        <p className="mt-0.5 text-xs text-neutral-500">
          Plain-English breakdown of why this node was included or skipped
        </p>
      </div>

      {!node ? (
        <div className="flex flex-1 items-center justify-center p-8 text-center text-sm text-neutral-500">
          Click any node in the graph or a test card above to inspect its exact provenance.
        </div>
      ) : (
        <div className="flex flex-1 flex-col gap-5 p-6">
          {/* Warm-tinted Node Header */}
          <div className="rounded-xl bg-[#FDF1EC] p-4">
            <div className="flex items-start justify-between gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
                {node.kind} Symbol
              </span>
              {node.line_span && (
                <span className="rounded-md bg-white px-2 py-0.5 font-mono text-[11px] font-medium text-neutral-700 shadow-sm">
                  {node.line_span}
                </span>
              )}
            </div>
            <div className="mt-1 break-all font-mono text-xs font-bold text-neutral-900">
              {node.id}
            </div>
            <div className="mt-1.5 text-xs text-neutral-600">
              Located in <span className="font-mono text-neutral-900">{node.file}</span>
            </div>
          </div>

          {/* Selection Reason */}
          <div>
            <div className="mb-1.5 text-xs font-semibold text-neutral-700">
              Selection Reason
            </div>
            {reasonInfo ? (
              <div className={`rounded-xl border p-3.5 ${reasonInfo.badge}`}>
                <div className="text-xs font-bold">{reasonInfo.title}</div>
                <p className="mt-1 text-xs opacity-90">{reasonInfo.explanation}</p>
              </div>
            ) : (
              <div className="rounded-xl border border-neutral-200 bg-neutral-50 p-3.5 text-xs text-neutral-600">
                {node.category === "changed"
                  ? "This symbol was edited directly in the git diff (root of impact search)."
                  : node.category === "intermediate"
                    ? "Intermediate function connecting changed code to downstream tests."
                    : "No dependency path or coverage overlap found — safely skipped."}
              </div>
            )}
          </div>

          {/* Change Classification */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-neutral-200 px-4 py-3 text-xs">
            <span className="font-medium text-neutral-600">Change Classification</span>
            <span className="rounded-md bg-neutral-100 px-2.5 py-1 font-mono font-semibold text-neutral-900">
              {node.change_type
                ? node.change_type
                : node.category === "pruned"
                  ? "unaffected"
                  : "transitive_dependent"}
            </span>
          </div>

          {/* Shortest Reasoning Path */}
          <div>
            <div className="mb-2 flex items-center justify-between text-xs">
              <span className="font-semibold text-neutral-700">Shortest Reasoning Path</span>
              <span className="text-neutral-500">
                {typeof node.distance === "number"
                  ? `${node.distance} ${node.distance === 1 ? "hop" : "hops"}`
                  : "No graph path"}
              </span>
            </div>

            {pathTokens.length > 0 ? (
              <div className="rounded-xl bg-neutral-900 p-3.5 font-mono text-xs text-white">
                <div className="flex flex-wrap items-center gap-1.5">
                  {pathTokens.map((tok, i) => (
                    <React.Fragment key={`${tok}-${i}`}>
                      {i > 0 && <span className="text-neutral-400">←</span>}
                      <span
                        className={`rounded-md px-2 py-1 ${
                          i === 0
                            ? "bg-[#C4000A] text-white"
                            : i === pathTokens.length - 1
                              ? "bg-white text-neutral-900 font-semibold"
                              : "bg-neutral-800 text-neutral-200"
                        }`}
                      >
                        {tok}
                      </span>
                    </React.Fragment>
                  ))}
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-dashed border-neutral-300 bg-neutral-50 p-3.5 text-xs text-neutral-500">
                No path from modified symbols. Test pruned safely.
              </div>
            )}
          </div>

          {/* Metrics Pair */}
          <div className="mt-auto grid grid-cols-2 gap-3 pt-1">
            <div className="rounded-xl border border-neutral-200 p-3.5">
              <div className="text-[11px] font-medium text-neutral-500">
                Historical Fails
              </div>
              <div className="mt-0.5 text-xl font-bold tabular-nums text-neutral-900">
                {node.fail_count ?? 0}
              </div>
            </div>
            <div className="rounded-xl border border-neutral-200 p-3.5">
              <div className="text-[11px] font-medium text-neutral-500">
                Avg Duration
              </div>
              <div className="mt-0.5 text-xl font-bold tabular-nums text-neutral-900">
                {typeof node.avg_duration_ms === "number"
                  ? `${node.avg_duration_ms.toFixed(1)} ms`
                  : "—"}
              </div>
            </div>
          </div>

          {fallbackFullSuite && fallbackReason && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-800">
              <span className="font-semibold">Fallback Trigger:</span> {fallbackReason}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
