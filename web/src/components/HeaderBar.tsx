"use client";

import React from "react";
import type { RepoKey } from "@/types/impactlens";

interface HeaderBarProps {
  selectedRepo: RepoKey;
  onSelectRepo: (repo: RepoKey) => void;
  isLiveApi: boolean;
  commitRange: string;
  commitSummary: string;
  fallbackActive: boolean;
  ciSavedPct: number;
  onJumpToSafety: () => void;
}

const REPO_OPTIONS: { key: RepoKey; label: string }[] = [
  { key: "click", label: "click" },
  { key: "flask", label: "flask" },
  { key: "rich", label: "rich" },
  { key: "requests", label: "requests" },
];

export function HeaderBar({
  selectedRepo,
  onSelectRepo,
  isLiveApi,
  commitRange,
  commitSummary,
  fallbackActive,
  ciSavedPct,
  onJumpToSafety,
}: HeaderBarProps) {
  return (
    <header className="flex flex-col gap-4 border-b border-neutral-100 pb-6 xl:flex-row xl:items-center xl:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-bold tracking-tight text-neutral-900">
            ImpactLens Dashboard
          </h1>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
              isLiveApi
                ? "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200"
                : "bg-neutral-100 text-neutral-600 ring-1 ring-inset ring-neutral-200"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isLiveApi ? "bg-emerald-500" : "bg-neutral-400"
              }`}
            />
            {isLiveApi ? "Live API" : "Sample Tearsheet"}
          </span>

          {fallbackActive && (
            <span className="inline-flex items-center rounded-full bg-red-50 px-2.5 py-0.5 text-xs font-semibold text-[#C4000A] ring-1 ring-inset ring-red-200">
              Full-Suite Fallback Active
            </span>
          )}
        </div>

        <p className="mt-1 truncate text-[13px] text-neutral-500" title={commitSummary}>
          <span className="font-semibold text-neutral-700">{selectedRepo}</span>{" "}
          (<span className="font-mono text-xs text-neutral-600">{commitRange}</span>) ·{" "}
          {commitSummary}
        </p>
      </div>

      {/* Right Controls: Repo Selector + Icon Actions + Crimson Highlight Pill */}
      <div className="flex shrink-0 flex-wrap items-center gap-2 sm:flex-nowrap">
        <div
          role="group"
          aria-label="Repository selector"
          className="inline-flex rounded-lg border border-neutral-200 bg-neutral-50 p-0.5"
        >
          {REPO_OPTIONS.map((opt) => {
            const active = selectedRepo === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                onClick={() => onSelectRepo(opt.key)}
                className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition-all ${
                  active
                    ? "bg-white text-neutral-900 shadow-sm ring-1 ring-neutral-200"
                    : "text-neutral-500 hover:text-neutral-900"
                }`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          onClick={onJumpToSafety}
          title="View Safety Fallbacks & Honest Limitations"
          className="flex h-8 w-8 items-center justify-center rounded-lg border border-neutral-200 bg-white text-neutral-600 transition-colors hover:border-neutral-400 hover:text-neutral-900"
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" className="h-4 w-4">
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v4m0 4h.01M10.29 3.86l-7.5 13A2 2 0 004.53 20h14.94a2 2 0 001.74-3.14l-7.5-13a2 2 0 00-3.42 0z" />
          </svg>
        </button>

        <div className="inline-flex whitespace-nowrap items-center rounded-lg bg-[#C4000A] px-3.5 py-2 text-xs font-bold tracking-wide text-white shadow-sm">
          {ciSavedPct.toFixed(1)}% CI Saved
        </div>
      </div>
    </header>
  );
}
