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
    <section className="flex flex-col border border-neutral-200 bg-white">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-neutral-200 px-5 py-3.5">
        <div>
          <h2 className="text-sm font-semibold tracking-tight text-neutral-950">
            Verified Test Generation Panel
          </h2>
          <p className="font-mono text-[11px] text-neutral-500">
            Optional LLM drafter strictly behind deterministic AST + 3× run + mutation gate
          </p>
        </div>

        <div className="inline-flex border border-neutral-200 bg-neutral-50 p-0.5 font-mono text-[11px]">
          {cases.map((c, idx) => (
            <button
              key={c.id}
              type="button"
              onClick={() => setActiveIdx(idx)}
              className={`px-2.5 py-1 transition-colors ${
                idx === activeIdx
                  ? c.decision === "ACCEPTED"
                    ? "bg-emerald-700 text-white"
                    : "bg-red-700 text-white"
                  : "text-neutral-600 hover:text-neutral-950"
              }`}
            >
              {c.decision}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-4 p-5">
        {/* Uncovered Target + Verdict */}
        <div className="flex flex-wrap items-center justify-between gap-2 border border-neutral-200 bg-neutral-50 px-3.5 py-2.5">
          <div className="min-w-0">
            <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              Uncovered Changed Function (0 covering tests)
            </div>
            <div className="truncate font-mono text-xs font-semibold text-neutral-950">
              {current.target_symbol_id}
            </div>
          </div>
          <span
            className={`border px-2.5 py-1 font-mono text-xs font-semibold tracking-wider ${
              isAccepted
                ? "border-emerald-700 bg-emerald-600 text-white"
                : "border-red-700 bg-red-600 text-white"
            }`}
          >
            {current.decision}
          </span>
        </div>

        {/* Drafted Test Code */}
        <div>
          <div className="mb-1.5 flex items-center justify-between font-mono text-[10px] uppercase tracking-wider text-neutral-500">
            <span>Drafted Test Candidate</span>
            <span className="normal-case text-neutral-400">{current.provider}</span>
          </div>
          <pre className="overflow-x-auto border border-neutral-200 bg-neutral-950 p-3 font-mono text-[11px] leading-relaxed text-neutral-100">
            <code>{current.drafted_test_code}</code>
          </pre>
        </div>

        {/* 3 Deterministic Verification Gates */}
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
          {/* Gate 1: AST Check */}
          <div
            className={`border p-3 ${
              current.ast_call_verified && current.no_mock_verified
                ? "border-emerald-300 bg-emerald-50/70"
                : "border-red-300 bg-red-50/70"
            }`}
          >
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider">
              <span className="text-neutral-600">1. AST Gate</span>
              <span
                className={
                  current.ast_call_verified && current.no_mock_verified
                    ? "font-semibold text-emerald-800"
                    : "font-semibold text-red-800"
                }
              >
                {current.ast_call_verified && current.no_mock_verified ? "PASS" : "FAIL"}
              </span>
            </div>
            <div className="mt-1 font-mono text-[11px] text-neutral-700">
              Calls {current.target_function}() · No mocking
            </div>
          </div>

          {/* Gate 2: 3x Determinism */}
          <div
            className={`border p-3 ${
              current.determinism_3x_passed
                ? "border-emerald-300 bg-emerald-50/70"
                : "border-neutral-200 bg-neutral-50"
            }`}
          >
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider">
              <span className="text-neutral-600">2. 3× Isolation</span>
              <span
                className={
                  current.determinism_3x_passed
                    ? "font-semibold text-emerald-800"
                    : "font-semibold text-neutral-500"
                }
              >
                {current.determinism_3x_passed ? "PASS (3/3)" : "SKIPPED"}
              </span>
            </div>
            <div className="mt-1 font-mono text-[11px] tabular-nums text-neutral-700">
              {current.run_durations_ms.length > 0
                ? current.run_durations_ms.map((d) => `${d.toFixed(1)}ms`).join(" · ")
                : "Blocked before execution"}
            </div>
          </div>

          {/* Gate 3: Mutation Gate */}
          <div
            className={`border p-3 ${
              current.mutants_killed > 0
                ? "border-emerald-300 bg-emerald-50/70"
                : "border-red-300 bg-red-50/70"
            }`}
          >
            <div className="flex items-center justify-between font-mono text-[10px] uppercase tracking-wider">
              <span className="text-neutral-600">3. Mutation Gate</span>
              <span
                className={
                  current.mutants_killed > 0
                    ? "font-semibold text-emerald-800"
                    : "font-semibold text-red-800"
                }
              >
                {current.mutants_killed > 0
                  ? `${current.mutants_killed}/${current.mutants_tested} KILLED`
                  : `0/${current.mutants_tested} KILLED`}
              </span>
            </div>
            <div className="mt-1 truncate font-mono text-[11px] text-neutral-700" title={current.killed_mutant_diff}>
              {current.killed_mutant_diff}
            </div>
          </div>
        </div>

        {current.rejection_reason && (
          <div className="border border-red-200 bg-red-50 px-3 py-2 font-mono text-xs text-red-800">
            Gate Rejection: {current.rejection_reason}
          </div>
        )}
      </div>
    </section>
  );
}
