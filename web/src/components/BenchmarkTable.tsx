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
    <section className="flex flex-col rounded-2xl border border-neutral-200 bg-white overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-100 px-6 py-4">
        <div>
          <h2 className="text-base font-bold text-neutral-900">
            Benchmark Tearsheet
          </h2>
          <p className="mt-0.5 text-xs text-neutral-500">
            Side-by-side comparison on {repoDisplayName} · mutant recall measured vs Full Suite kills
          </p>
        </div>
        <span className="rounded-full bg-[#FDF1EC] px-3 py-1 text-[11px] font-semibold text-[#C4000A]">
          {isSample ? "Sample Tearsheet (is_sample: true)" : "Live Benchmark"}
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left">
          <thead>
            <tr className="border-b border-neutral-100 bg-neutral-50/70 text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
              <th className="px-5 py-3">Strategy</th>
              <th className="px-4 py-3 text-right">% Selected</th>
              <th className="px-4 py-3 text-right">Mutant Recall</th>
              <th className="px-4 py-3 text-right">CI Time Saved</th>
              <th className="px-5 py-3 text-right">Index Overhead</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100 text-[13px]">
            {strategies.map((row) => {
              const isHybrid = row.strategy.includes("Hybrid");
              return (
                <tr
                  key={row.strategy}
                  className={
                    isHybrid
                      ? "bg-[#FDF1EC]/90 font-semibold text-neutral-950"
                      : "hover:bg-neutral-50/80 text-neutral-700"
                  }
                >
                  <td className="px-5 py-3.5">
                    <div className="flex items-center gap-2.5">
                      <span
                        className={`inline-block h-2 w-2 rounded-full ${
                          isHybrid ? "bg-[#C4000A]" : "bg-neutral-300"
                        }`}
                      />
                      <span>{row.strategy}</span>
                    </div>
                  </td>
                  <td className="px-4 py-3.5 text-right tabular-nums">
                    <div className="inline-flex items-center justify-end gap-2.5">
                      <div className="hidden h-2 w-14 overflow-hidden rounded-full bg-neutral-200 sm:block">
                        <div
                          className={`h-full rounded-full ${
                            isHybrid ? "bg-[#C4000A]" : "bg-neutral-700"
                          }`}
                          style={{ width: `${Math.min(100, row.tests_selected_pct)}%` }}
                        />
                      </div>
                      <span>{row.tests_selected_pct.toFixed(1)}%</span>
                    </div>
                  </td>
                  <td className="px-4 py-3.5 text-right tabular-nums">
                    <span
                      className={`inline-flex rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        row.mutant_recall_pct >= 99.9
                          ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                          : row.mutant_recall_pct < 75
                            ? "bg-red-50 text-red-700 ring-1 ring-red-200"
                            : "bg-neutral-100 text-neutral-700"
                      }`}
                    >
                      {row.mutant_recall_pct.toFixed(1)}%
                    </span>
                  </td>
                  <td className="px-4 py-3.5 text-right tabular-nums font-medium">
                    {row.wall_clock_saved_pct.toFixed(1)}%
                  </td>
                  <td className="px-5 py-3.5 text-right font-mono text-xs tabular-nums text-neutral-500">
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
