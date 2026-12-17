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
}: HeaderBarProps) {
  return (
    <header className="border-b border-neutral-200 bg-white">
      <div className="mx-auto flex max-w-[1440px] flex-col gap-4 px-6 py-5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-3">
            <div className="flex items-center gap-2.5">
              <span className="inline-flex h-6 w-6 items-center justify-center border border-neutral-900 bg-neutral-950 text-[11px] font-mono font-semibold text-white">
                IL
              </span>
              <h1 className="text-lg font-semibold tracking-tight text-neutral-950">
                ImpactLens
              </h1>
            </div>

            <span className="text-neutral-300">/</span>

            <span className="font-mono text-xs uppercase tracking-widest text-neutral-500">
              Deterministic Change-Impact Control Plane
            </span>

            <span
              className={`inline-flex items-center gap-1.5 border px-2 py-0.5 font-mono text-[11px] font-medium ${
                isLiveApi
                  ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                  : "border-neutral-300 bg-neutral-100 text-neutral-700"
              }`}
              title={
                isLiveApi
                  ? "Connected to local FastAPI control plane"
                  : "Using precomputed static JSON tearsheets (is_sample: true)"
              }
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isLiveApi ? "bg-emerald-600" : "bg-neutral-500"
                }`}
              />
              {isLiveApi ? "Live API" : "Sample Tearsheet"}
            </span>

            {fallbackActive && (
              <span className="inline-flex items-center border border-red-300 bg-red-50 px-2 py-0.5 font-mono text-[11px] font-medium text-red-700">
                FULL-SUITE FALLBACK ACTIVE
              </span>
            )}
          </div>

          <p className="font-mono text-xs text-neutral-500">
            <span className="text-neutral-800">{commitRange}</span>
            <span className="mx-2 text-neutral-300">·</span>
            <span>{commitSummary}</span>
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono text-[11px] uppercase tracking-wider text-neutral-500">
            Target Repo
          </span>
          <div
            role="group"
            aria-label="Repository selector"
            className="inline-flex border border-neutral-300 bg-neutral-50 p-0.5"
          >
            {REPO_OPTIONS.map((opt) => {
              const active = selectedRepo === opt.key;
              return (
                <button
                  key={opt.key}
                  type="button"
                  onClick={() => onSelectRepo(opt.key)}
                  className={`px-3 py-1.5 font-mono text-xs transition-colors ${
                    active
                      ? "bg-neutral-950 font-medium text-white"
                      : "text-neutral-600 hover:bg-neutral-200/70 hover:text-neutral-950"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </header>
  );
}
