"use client";

import React, { useEffect, useState } from "react";
import type { TestGenerationCase } from "@/types/impactlens";

interface TestGeneratorPanelProps {
  cases: TestGenerationCase[];
}

export function TestGeneratorPanel({ cases }: TestGeneratorPanelProps) {
  const [activeIdx, setActiveIdx] = useState(0);

  useEffect(() => {
    setActiveIdx(0);
  }, [cases]);

  const current = cases[activeIdx] ?? cases[0];
  if (!current) return null;

  const isAccepted = current.decision === "ACCEPTED";

  return (
    <section className="flex flex-col rounded-2xl border border-neutral-200 bg-white overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-100 px-6 py-4">
        <div>
          <h2 className="text-base font-bold text-neutral-900">
            Verified Test Generation Panel
          </h2>
          <p className="mt-0.5 text-xs text-neutral-500">
            LLM drafts are rejected unless AST call, 3× isolation, and mutant-kill gates all pass
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-neutral-200 bg-neutral-50 p-1 text-xs font-semibold">
          {cases.map((c, idx) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setActiveIdx(idx)}
              className={`rounded-md px-3 py-1 transition-all ${
                idx === activeIdx
                  ? c.decision === "ACCEPTED"
                    ? "bg-emerald-600 text-white shadow-sm"
                    : "bg-[#C4000A] text-white shadow-sm"
                  : "text-neutral-500 hover:text-neutral-900"
              }`}
            >
              {c.decision}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-4 p-6">
        {/* Target Summary */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-[#FDF1EC] px-4 py-3">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-neutral-500">
              Uncovered Changed Function (0 tests)
            </div>
            <div className="truncate font-mono text-xs font-bold text-neutral-900">
              {current.target_symbol_id}
            </div>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-xs font-bold tracking-wide ${
              isAccepted
                ? "bg-emerald-600 text-white"
                : "bg-[#C4000A] text-white"
            }`}
          >
            {current.decision}
          </span>
        </div>

        {/* Code Preview */}
        <div>
          <div className="mb-1.5 flex items-center justify-between text-xs">
            <span className="font-semibold text-neutral-700">Drafted Pytest Candidate</span>
            <span className="font-mono text-[11px] text-neutral-400">{current.provider}</span>
          </div>
          <pre className="overflow-x-auto rounded-xl bg-neutral-900 p-4 font-mono text-xs leading-relaxed text-neutral-100">
            <code>{current.drafted_test_code}</code>
          </pre>
        </div>

        {/* 3 Verification Gate Cards */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div
            className={`rounded-xl border p-3.5 ${
              current.ast_call_verified && current.no_mock_verified
                ? "border-emerald-200 bg-emerald-50/70"
                : "border-red-200 bg-red-50/70"
            }`}
          >
            <div className="flex items-center justify-between text-xs font-bold">
              <span className="text-neutral-700">1. AST & No-Mock</span>
              <span
                className={
                  current.ast_call_verified && current.no_mock_verified
                    ? "text-emerald-700"
                    : "text-[#C4000A]"
                }
              >
                {current.ast_call_verified && current.no_mock_verified ? "PASS" : "FAIL"}
              </span>
            </div>
            <p className="mt-1 text-xs text-neutral-600">
              Verifies real call to <code className="font-mono">{current.target_function}()</code>
            </p>
          </div>

          <div
            className={`rounded-xl border p-3.5 ${
              current.determinism_3x_passed
                ? "border-emerald-200 bg-emerald-50/70"
                : "border-neutral-200 bg-neutral-50"
            }`}
          >
            <div className="flex items-center justify-between text-xs font-bold">
              <span className="text-neutral-700">2. 3× Determinism</span>
              <span
                className={
                  current.determinism_3x_passed ? "text-emerald-700" : "text-neutral-500"
                }
              >
                {current.determinism_3x_passed ? "3/3 PASS" : "SKIPPED"}
              </span>
            </div>
            <p className="mt-1 font-mono text-[11px] tabular-nums text-neutral-600">
              {current.run_durations_ms.length > 0
                ? current.run_durations_ms.map((d) => `${d.toFixed(1)}ms`).join(" · ")
                : "Blocked at AST gate"}
            </p>
          </div>

          <div
            className={`rounded-xl border p-3.5 ${
              current.mutants_killed > 0
                ? "border-emerald-200 bg-emerald-50/70"
                : "border-red-200 bg-red-50/70"
            }`}
          >
            <div className="flex items-center justify-between text-xs font-bold">
              <span className="text-neutral-700">3. Mutation Gate</span>
              <span
                className={
                  current.mutants_killed > 0 ? "text-emerald-700" : "text-[#C4000A]"
                }
              >
                {current.mutants_killed}/{current.mutants_tested} Killed
              </span>
            </div>
            <p
              className="mt-1 truncate font-mono text-[11px] text-neutral-600"
              title={current.killed_mutant_diff}
            >
              {current.killed_mutant_diff}
            </p>
          </div>
        </div>

        {current.rejection_reason && (
          <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-800">
            <span className="font-semibold">Gate Blocked Candidate:</span>{" "}
            {current.rejection_reason}
          </div>
        )}
      </div>
    </section>
  );
}
