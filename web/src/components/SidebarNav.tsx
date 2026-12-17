"use client";

import React from "react";
import type { RepoKey } from "@/types/impactlens";

export type NavSection =
  | "overview"
  | "graph"
  | "benchmarks"
  | "generator"
  | "safety";

interface SidebarNavProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  selectedRepo: RepoKey;
  isLiveApi: boolean;
}

const NAV_ITEMS: { id: NavSection; label: string; icon: React.ReactNode }[] = [
  {
    id: "overview",
    label: "Dashboard",
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-[18px] w-[18px] shrink-0">
        <path strokeLinecap="round" strokeLinejoin="round" d="M3 10.5L12 3l9 7.5V20a1 1 0 01-1 1h-5.5v-6.5h-5V21H4a1 1 0 01-1-1v-9.5z" />
      </svg>
    ),
  },
  {
    id: "graph",
    label: "Impact Graph",
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-[18px] w-[18px] shrink-0">
        <circle cx="6" cy="12" r="2.5" />
        <circle cx="18" cy="6" r="2.5" />
        <circle cx="18" cy="18" r="2.5" />
        <path strokeLinecap="round" d="M8.3 10.9l7.4-3.8M8.3 13.1l7.4 3.8" />
      </svg>
    ),
  },
  {
    id: "benchmarks",
    label: "Benchmarks",
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-[18px] w-[18px] shrink-0">
        <path strokeLinecap="round" strokeLinejoin="round" d="M5 20V12m7 8V5m7 15v-9" />
      </svg>
    ),
  },
  {
    id: "generator",
    label: "Test Generator",
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-[18px] w-[18px] shrink-0">
        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m5 2a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
    ),
  },
  {
    id: "safety",
    label: "Fallback & Limits",
    icon: (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-[18px] w-[18px] shrink-0">
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 3l8 4v5c0 5-3.5 8.5-8 9-4.5-.5-8-4-8-9V7l8-4z" />
      </svg>
    ),
  },
];

export function SidebarNav({
  activeSection,
  onSelectSection,
  collapsed,
  onToggleCollapse,
  selectedRepo,
  isLiveApi,
}: SidebarNavProps) {
  return (
    <aside
      className={`flex shrink-0 flex-col justify-between border-b border-neutral-100 bg-white px-5 py-7 transition-all duration-200 lg:border-b-0 lg:border-r lg:border-neutral-100 ${
        collapsed ? "lg:w-[88px] lg:px-3" : "lg:w-[238px]"
      }`}
    >
      <div>
        {/* Brand Wordmark */}
        <div
          className={`flex items-center gap-2.5 px-2 ${
            collapsed ? "justify-center" : ""
          }`}
        >
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#C4000A] text-white shadow-sm">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" className="h-5 w-5">
              <circle cx="11" cy="11" r="6.5" />
              <path strokeLinecap="round" d="M16 16l4.5 4.5M11 8v6M8 11h6" />
            </svg>
          </div>
          {!collapsed && (
            <div className="flex flex-col leading-none">
              <span className="text-[19px] font-extrabold tracking-tight text-[#C4000A]">
                ImpactLens
              </span>
              <span className="mt-0.5 text-[10px] font-semibold uppercase tracking-wider text-neutral-400">
                Test Engine
              </span>
            </div>
          )}
        </div>

        {/* Navigation Links */}
        <nav aria-label="Workspace sections" className="mt-9 flex flex-row flex-wrap gap-1.5 lg:flex-col">
          {NAV_ITEMS.map((item) => {
            const active = activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectSection(item.id)}
                title={item.label}
                className={`flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-[13.5px] font-medium transition-all ${
                  collapsed ? "justify-center px-2.5" : ""
                } ${
                  active
                    ? "bg-[#C4000A] text-white shadow-sm"
                    : "text-neutral-500 hover:bg-[#FDF1EC]/80 hover:text-neutral-900"
                }`}
              >
                {item.icon}
                {!collapsed && <span>{item.label}</span>}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Bottom Engine Profile & Utility Buttons (HoMS style) */}
      <div className="mt-8 hidden flex-col items-center pt-6 lg:flex">
        <div
          className={`flex h-14 w-14 items-center justify-center rounded-full border-2 ${
            isLiveApi
              ? "border-emerald-500 bg-emerald-50 text-emerald-700"
              : "border-[#FDE0D5] bg-[#FDF1EC] text-[#C4000A]"
          }`}
        >
          <span className="font-mono text-sm font-bold uppercase">
            {selectedRepo.slice(0, 2)}
          </span>
        </div>

        {!collapsed && (
          <div className="mt-3 text-center">
            <div className="text-sm font-bold text-neutral-900">
              {isLiveApi ? "Live Local Engine" : "Deterministic Core"}
            </div>
            <div className="mt-0.5 font-mono text-[11px] font-medium text-neutral-500">
              DuckDB · AST · Cov
            </div>
          </div>
        )}

        <div className="mt-4 flex items-center gap-2.5">
          <button
            type="button"
            onClick={() => onSelectSection("safety")}
            title="View Engine Limits & Fallback Rules"
            className="flex h-8 w-8 items-center justify-center rounded-md border border-neutral-300 bg-white text-neutral-700 transition-colors hover:border-neutral-900 hover:text-neutral-950"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-4 w-4">
              <circle cx="12" cy="12" r="3" />
              <path strokeLinecap="round" strokeLinejoin="round" d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z" />
            </svg>
          </button>
          <button
            type="button"
            onClick={onToggleCollapse}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="flex h-8 w-8 items-center justify-center rounded-md border border-neutral-300 bg-white text-neutral-700 transition-colors hover:border-neutral-900 hover:text-neutral-950"
          >
            <svg
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.1"
              className={`h-4 w-4 transition-transform ${collapsed ? "" : "rotate-180"}`}
            >
              <path strokeLinecap="round" strokeLinejoin="round" d="M13 7l5 5-5 5M6 7l5 5-5 5" />
            </svg>
          </button>
        </div>
      </div>
    </aside>
  );
}
