"use client";

import React, { useState } from "react";
import type { ImpactGraphNode, RepoTearsheet, StrategyMetric } from "@/types/impactlens";

interface SummaryCardsProps {
  tearsheet: RepoTearsheet;
  onTraceNode: (node: ImpactGraphNode) => void;
}

const REASON_READABLE: Record<
  string,
  { title: string; badgeClass: string; summary: string }
> = {
  dynamic_cov: {
    title: "Dynamic Coverage",
    badgeClass: "bg-amber-50 text-amber-800 ring-1 ring-amber-200",
    summary: "Executed changed line in recent run",
  },
  static_fallback: {
    title: "Static Call Path",
    badgeClass: "bg-blue-50 text-blue-800 ring-1 ring-blue-200",
    summary: "Calls changed symbol via AST graph",
  },
  risk_sample: {
    title: "5% Safety Sample",
    badgeClass: "bg-purple-50 text-purple-800 ring-1 ring-purple-200",
    summary: "Weighted safety-net test (fails & churn)",
  },
  full_suite_fallback: {
    title: "Full Fallback",
    badgeClass: "bg-red-50 text-[#C4000A] ring-1 ring-red-200",
    summary: "Module or config edit triggered full run",
  },
};

function shortStrategyLabel(name: string): string {
  if (name.includes("Full")) return "Full";
  if (name.includes("Same-file")) return "File";
  if (name.includes("testmon")) return "Testmon";
  if (name.includes("Static")) return "Static";
  if (name.includes("Hybrid")) return "Hybrid";
  return name.slice(0, 7);
}

export function SummaryCards({ tearsheet, onTraceNode }: SummaryCardsProps) {
  const [hoveredStrategy, setHoveredStrategy] = useState<StrategyMetric | null>(null);

  const impactedTests = tearsheet.nodes.filter(
    (n) =>
      n.kind === "test" &&
      n.category !== "pruned"
  );

  // Use Strategy bars for the signature HoMS rounded-capsule chart
  const strategies = tearsheet.strategies;

  return (
    <div className="flex flex-col gap-7">
      {/* Upper Row: 2 Equal-Width Warm-Peach Borderless Cards (HoMS pattern) */}
      <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
        {/* Card 1: Selected vs Skipped Pair */}
        <div className="flex flex-col justify-between rounded-2xl bg-[#FDF1EC] px-7 py-6">
          <div className="flex items-center gap-2.5">
            <span className="text-[#F05A5B]">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-5 w-5">
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 18h6m-5 3h4M12 2a7 7 0 00-4 12.74V16a1 1 0 001 1h6a1 1 0 001-1v-1.26A7 7 0 0012 2z" />
              </svg>
            </span>
            <h2 className="text-[15px] font-semibold text-neutral-800">
              Test Selection Scope
            </h2>
          </div>

          <div className="my-4 flex items-center gap-6">
            <div>
              <div className="text-4xl font-extrabold tracking-tight tabular-nums text-neutral-900">
                {tearsheet.selected_count}
              </div>
              <div className="mt-1 text-xs font-medium text-neutral-600">
                Tests Selected ({tearsheet.selection_pct.toFixed(1)}%)
              </div>
            </div>

            <div className="h-12 w-[2px] bg-neutral-800" />

            <div>
              <div className="text-4xl font-extrabold tracking-tight tabular-nums text-neutral-900">
                {tearsheet.skipped_count}
              </div>
              <div className="mt-1 text-xs font-medium text-neutral-600">
                Safely Skipped Tests
              </div>
            </div>
          </div>

          <div className="text-xs text-neutral-600">
            Reverse-BFS depth{" "}
            <span className="font-semibold text-neutral-900">{tearsheet.bfs_depth_used}</span>
            {tearsheet.has_signature_change
              ? " (broadened for signature change)"
              : " (body-only change precision)"}
          </div>
        </div>

        {/* Card 2: Minimalist Capsule Bar Chart (HoMS Hostel Traffic style) */}
        <div className="flex flex-col justify-between rounded-2xl bg-[#FDF1EC] px-7 py-6">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <span className="text-[#F05A5B]">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="h-5 w-5">
                  <rect x="6" y="3" width="12" height="18" rx="3" />
                  <circle cx="12" cy="8" r="1.5" fill="currentColor" />
                  <circle cx="12" cy="12" r="1.5" fill="currentColor" />
                  <circle cx="12" cy="16" r="1.5" fill="currentColor" />
                </svg>
              </span>
              <h2 className="text-[15px] font-semibold text-neutral-800">
                Mutant Recall by Strategy
              </h2>
            </div>
            <span className="text-xs font-medium text-neutral-500">
              {hoveredStrategy
                ? `${hoveredStrategy.strategy}: ${hoveredStrategy.mutant_recall_pct.toFixed(0)}% recall`
                : "Hover bar for metrics"}
            </span>
          </div>

          {/* Capsule Pill Bars */}
          <div className="mt-4 flex h-[108px] items-end justify-between gap-3 px-2">
            {strategies.map((s, idx) => {
              const heightPct = Math.max(22, Math.round(s.mutant_recall_pct));
              const isCoral = idx % 2 === 1 || s.strategy.includes("Hybrid");
              return (
                <button
                  key={s.strategy}
                  type="button"
                  onMouseEnter={() => setHoveredStrategy(s)}
                  onMouseLeave={() => setHoveredStrategy(null)}
                  className="group flex flex-1 flex-col items-center gap-2 focus:outline-none"
                >
                  <span className="text-[10px] font-semibold tabular-nums text-neutral-600 opacity-85 group-hover:opacity-100">
                    {s.mutant_recall_pct.toFixed(0)}%
                  </span>
                  <div className="flex h-[68px] w-full items-end justify-center">
                    <div
                      className={`w-4 rounded-full transition-all duration-200 group-hover:scale-105 ${
                        s.strategy.includes("Hybrid")
                          ? "bg-[#C4000A]"
                          : isCoral
                            ? "bg-[#FF7676]"
                            : "bg-[#262626]"
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                  <span className="text-[11px] font-medium text-neutral-600">
                    {shortStrategyLabel(s.strategy)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {/* Structured Outlined Test Cards (HoMS "Your Ongoing Reservations" pattern) */}
      <div>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-neutral-900">
            Selected Tests & Why They Were Picked
          </h2>
          <span className="text-xs text-neutral-500">
            Click &ldquo;Trace Path&rdquo; on any test card to inspect its call chain below
          </span>
        </div>

        <div className="flex flex-col gap-3">
          {impactedTests.map((testNode) => {
            const meta = REASON_READABLE[testNode.selection_reason ?? ""] ?? {
              title: "Selected",
              badgeClass: "bg-neutral-100 text-neutral-700 ring-1 ring-neutral-200",
              summary: "Matched change-impact rule",
            };
            const hopDisplay =
              typeof testNode.distance === "number"
                ? `${testNode.distance}`
                : "5%";
            const hopSub =
              typeof testNode.distance === "number"
                ? testNode.distance === 1
                  ? "Hop Away"
                  : "Hops Away"
                : "Safety Net";

            return (
              <div
                key={testNode.id}
                className="flex flex-col gap-4 rounded-xl border border-neutral-300 bg-white px-6 py-4 transition-colors hover:border-neutral-400 md:flex-row md:items-center md:justify-between"
              >
                {/* Left Hero Metric + Vertical Divider + Aligned Metadata */}
                <div className="flex flex-col gap-4 md:flex-row md:items-center md:gap-6">
                  <div className="min-w-[84px] text-left md:text-center">
                    <div className="text-2xl font-extrabold tracking-tight tabular-nums text-neutral-900">
                      {hopDisplay}
                    </div>
                    <div className="text-xs font-medium text-neutral-500">
                      {hopSub}
                    </div>
                  </div>

                  <div className="hidden h-14 w-[1.5px] bg-neutral-800 md:block" />

                  <div className="grid grid-cols-[118px_10px_1fr] gap-y-1 text-[13px]">
                    <span className="font-medium text-neutral-800">Test Target</span>
                    <span className="text-neutral-400">:</span>
                    <span className="truncate font-mono text-xs font-semibold text-neutral-900">
                      {testNode.id}
                    </span>

                    <span className="font-medium text-neutral-800">Reason</span>
                    <span className="text-neutral-400">:</span>
                    <span className="text-neutral-600">
                      <span
                        className={`mr-2 inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-semibold ${meta.badgeClass}`}
                      >
                        {meta.title}
                      </span>
                      <span className="hidden sm:inline text-xs text-neutral-500">
                        {meta.summary}
                      </span>
                    </span>

                    <span className="font-medium text-neutral-800">Reasoning Path</span>
                    <span className="text-neutral-400">:</span>
                    <span className="truncate font-mono text-xs text-neutral-700">
                      {testNode.shortest_path ?? "—"}
                    </span>
                  </div>
                </div>

                {/* Right Action Button */}
                <div className="flex shrink-0 items-center justify-end gap-3">
                  {typeof testNode.avg_duration_ms === "number" && (
                    <span className="text-xs font-medium tabular-nums text-neutral-400">
                      {testNode.avg_duration_ms.toFixed(1)} ms
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => onTraceNode(testNode)}
                    className="rounded-lg bg-[#C4000A] px-4 py-2 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-[#A30008]"
                  >
                    Trace Path
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
