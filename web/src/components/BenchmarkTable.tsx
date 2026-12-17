"use client";

import React from "react";
import type { StrategyMetric } from "@/types/impactlens";

interface BenchmarkTableProps {
  strategies: StrategyMetric[];
  isSample: boolean;
  repoDisplayName: string;
}

export function BenchmarkTable({
  strategies,
  isSample,
  repoDisplayName,
}: BenchmarkTableProps) {
  return (
    <section className="flex flex-col border border-neutral-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 px-5 py-3.5">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-neutral-950">
            Benchmark Tearsheet
          </h2>
          <p className="font-mono text-[11px] text-neutral-500">
            5-strategy comparison on {repoDisplayName} · mutant recall measured vs Full Suite kills
          </p>
        </div>
        <span className="border border-neutral-200 bg-neutral-50 px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider text-neutral-600">
          {isSample ? "is_sample: true" : "live benchmark"}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-neutral-200 bg-neutral-50 font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              <th className="px-4 py-2.5 font-medium">Strategy</th>
              <th className="px-4 py-2.5 font-medium text-right">% Selected</th>
              <th className="px-4 py-2.5 font-medium text-right">Mutant Recall</th>
              <th className="px-4 py-2.5 font-medium text-right">CI Time Saved</th>
              <th className="px-4 py-2.5 font-medium text-right">Index Overhead</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100 font-mono text-xs">
            {strategies.map((row) => {
              const isHybrid = row.strategy.includes("Hybrid");
              return (
                <tr
                  key={row.strategy}
                  className={isHybrid ? "bg-neutral-950 text-white" : "hover:bg-neutral-50"}
                >
                  <td className="px-4 py-3 font-medium">
                    <div className="flex items-center gap-2">
                      {isHybrid && (
                        <span className="inline-block h-1.5 w-1.5 bg-amber-400" />
                      )}
                      <span>{row.strategy}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">
                    <div className="inline-flex items-center justify-end gap-2">
                      <div
                        className={`hidden h-1.5 w-14 overflow-hidden sm:block ${
                          isHybrid ? "bg-neutral-800" : "bg-neutral-200"
                        }`}
                      >
                        <div
                          className={isHybrid ? "h-full bg-white" : "h-full bg-neutral-700"}
                          style={{ width: `${Math.min(100, row.tests_selected_pct)}%` }}
                        />
                      </div>
                      <span>{row.tests_selected_pct.toFixed(1)}%</span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">
                    <span
                      className={`inline-block px-1.5 py-0.5 ${
                        row.mutant_recall_pct >= 99.9
                          ? isHybrid
                            ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                            : "text-emerald-700 font-semibold"
                          : row.mutant_recall_pct < 75
                            ? "text-red-600"
                            : isHybrid
                              ? "text-neutral-200"
                              : "text-neutral-800"
                      }`}
                    >
                      {row.mutant_recall_pct.toFixed(1)}%
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">
                    {row.wall_clock_saved_pct.toFixed(1)}%
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums">
                    {row.indexing_overhead_ms > 0
                      ? `${row.indexing_overhead_ms.toFixed(1)} ms`
                      : "0.0 ms"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
