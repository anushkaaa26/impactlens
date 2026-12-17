"use client";

import React, { useEffect, useState } from "react";
import { BenchmarkTable } from "@/components/BenchmarkTable";
import { HeaderBar } from "@/components/HeaderBar";
import { ImpactGraph } from "@/components/ImpactGraph";
import { ReasoningInspector } from "@/components/ReasoningInspector";
import { TestGeneratorPanel } from "@/components/TestGeneratorPanel";
import type {
  ImpactGraphNode,
  RepoKey,
  RepoTearsheet,
  SampleBenchmarkFile,
} from "@/types/impactlens";

export default function DashboardPage() {
  const [sampleData, setSampleData] = useState<SampleBenchmarkFile | null>(null);
  const [selectedRepo, setSelectedRepo] = useState<RepoKey>("click");
  const [liveTearsheet, setLiveTearsheet] = useState<RepoTearsheet | null>(null);
  const [isLiveApi, setIsLiveApi] = useState(false);
  const [selectedNode, setSelectedNode] = useState<ImpactGraphNode | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    async function loadInitial() {
      try {
        const res = await fetch("/data/sample_benchmark.json");
        if (res.ok) {
          const json = (await res.json()) as SampleBenchmarkFile;
          if (!cancelled) {
            setSampleData(json);
            const defaultRepo = json.repos.click;
            if (defaultRepo) {
              const firstTest =
                defaultRepo.nodes.find((n) => n.category === "static_fallback") ??
                defaultRepo.nodes.find((n) => n.category === "dynamic_cov") ??
                defaultRepo.nodes[0] ??
                null;
              setSelectedNode(firstTest);
            }
          }
        }
      } catch {
        // Handled cleanly below
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    loadInitial();
    return () => {
      cancelled = true;
    };
  }, []);

  // Optional FastAPI Live API probe when running locally or NEXT_PUBLIC_API_URL is configured
  useEffect(() => {
    let cancelled = false;
    const configuredUrl = process.env.NEXT_PUBLIC_API_URL;
    const isLocalHost =
      typeof window !== "undefined" &&
      (window.location.hostname === "localhost" ||
        window.location.hostname === "127.0.0.1");

    if (!configuredUrl && !isLocalHost) {
      setIsLiveApi(false);
      setLiveTearsheet(null);
      return;
    }

    const baseUrl = (configuredUrl || "http://127.0.0.1:8000").replace(/\/$/, "");

    async function probeLiveApi() {
      try {
        const healthRes = await fetch(`${baseUrl}/health`, {
          signal: AbortSignal.timeout(1500),
        });
        if (!healthRes.ok) return;
        const health = await healthRes.json();
        if (!health?.indexed) return;

        const [selRes, benchRes] = await Promise.all([
          fetch(`${baseUrl}/select?base=HEAD~1&head=HEAD`),
          fetch(`${baseUrl}/benchmark?repo=${selectedRepo}`),
        ]);
        if (!selRes.ok || !benchRes.ok) return;
        const selData = await selRes.json();
        const benchData = await benchRes.json();

        if (!cancelled && selData && Array.isArray(selData.graph_nodes)) {
          // Only override with live tearsheet if user hasn't picked a different sample or when live repo matches
          if (benchData?.tearsheet && !benchData.is_sample) {
            setIsLiveApi(true);
            setLiveTearsheet({
              repo: selectedRepo,
              display_name: benchData.tearsheet.repo_name || "impactlens (local)",
              commit_range: `${selData.base}...${selData.head}`,
              commit_summary: "Live FastAPI local repository diff selection",
              total_tests: selData.total_tests,
              selected_count: selData.selected_count,
              skipped_count: selData.skipped_count,
              selection_pct: selData.selection_pct,
              fallback_full_suite: selData.fallback_full_suite,
              fallback_reason: selData.fallback_reason,
              has_signature_change: selData.has_signature_change,
              bfs_depth_used: selData.bfs_depth_used,
              nodes: selData.graph_nodes,
              edges: selData.graph_edges,
              strategies: benchData.tearsheet.strategies,
              generation_cases:
                sampleData?.repos[selectedRepo]?.generation_cases ?? [],
            });
          }
        }
      } catch {
        if (!cancelled) {
          setIsLiveApi(false);
          setLiveTearsheet(null);
        }
      }
    }

    probeLiveApi();
    return () => {
      cancelled = true;
    };
  }, [selectedRepo, sampleData]);

  const activeTearsheet: RepoTearsheet | null =
    liveTearsheet ?? sampleData?.repos[selectedRepo] ?? null;

  const handleSelectRepo = (repo: RepoKey) => {
    setSelectedRepo(repo);
    setLiveTearsheet(null);
    setIsLiveApi(false);
    const next = sampleData?.repos[repo];
    if (next) {
      const preferred =
        next.nodes.find((n) => n.category === "static_fallback") ??
        next.nodes.find((n) => n.category === "dynamic_cov") ??
        next.nodes[0] ??
        null;
      setSelectedNode(preferred);
    }
  };

  if (loading || !activeTearsheet) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#f6f6f5] font-mono text-xs text-neutral-500">
        Loading ImpactLens control plane…
      </main>
    );
  }

  const hybridMetric = activeTearsheet.strategies.find((s) =>
    s.strategy.includes("Hybrid")
  );

  return (
    <div className="min-h-screen bg-[#f6f6f5] text-neutral-950">
      <HeaderBar
        selectedRepo={selectedRepo}
        onSelectRepo={handleSelectRepo}
        isLiveApi={isLiveApi}
        commitRange={activeTearsheet.commit_range}
        commitSummary={activeTearsheet.commit_summary}
        fallbackActive={activeTearsheet.fallback_full_suite}
      />

      <main className="mx-auto flex max-w-[1440px] flex-col gap-5 px-6 py-6">
        {/* Top KPI Control Strip */}
        <section className="grid grid-cols-2 gap-px border border-neutral-200 bg-neutral-200 lg:grid-cols-4">
          <div className="bg-white px-5 py-4">
            <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              Selected Subset
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-semibold tabular-nums text-neutral-950">
                {activeTearsheet.selected_count} / {activeTearsheet.total_tests}
              </span>
              <span className="font-mono text-xs text-neutral-500">
                ({activeTearsheet.selection_pct.toFixed(1)}%)
              </span>
            </div>
          </div>

          <div className="bg-white px-5 py-4">
            <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              Pruned / Skipped
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-semibold tabular-nums text-neutral-950">
                {activeTearsheet.skipped_count}
              </span>
              <span className="font-mono text-xs text-emerald-700">
                {hybridMetric
                  ? `${hybridMetric.wall_clock_saved_pct.toFixed(1)}% CI time saved`
                  : "targeted"}
              </span>
            </div>
          </div>

          <div className="bg-white px-5 py-4">
            <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              Mutant Recall (Hybrid)
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-semibold tabular-nums text-neutral-950">
                {hybridMetric ? `${hybridMetric.mutant_recall_pct.toFixed(1)}%` : "100.0%"}
              </span>
              <span className="font-mono text-xs text-neutral-500">
                vs Full Suite kills
              </span>
            </div>
          </div>

          <div className="bg-white px-5 py-4">
            <div className="font-mono text-[10px] uppercase tracking-wider text-neutral-500">
              Graph Traversal & Safety
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="font-mono text-2xl font-semibold tabular-nums text-neutral-950">
                depth={activeTearsheet.bfs_depth_used}
              </span>
              <span className="font-mono text-xs text-neutral-500">
                {activeTearsheet.fallback_full_suite
                  ? "fallback triggered"
                  : "+ 5% risk net"}
              </span>
            </div>
          </div>
        </section>

        {/* Primary Split: Interactive Impact Graph + Reasoning Path Inspector */}
        <section className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          <div className="lg:col-span-8">
            <ImpactGraph
              nodes={activeTearsheet.nodes}
              edges={activeTearsheet.edges}
              selectedNodeId={selectedNode?.id ?? null}
              onSelectNode={(n) => setSelectedNode(n)}
              bfsDepthUsed={activeTearsheet.bfs_depth_used}
              hasSignatureChange={activeTearsheet.has_signature_change}
            />
          </div>
          <div className="lg:col-span-4">
            <ReasoningInspector
              node={selectedNode}
              fallbackFullSuite={activeTearsheet.fallback_full_suite}
              fallbackReason={activeTearsheet.fallback_reason}
            />
          </div>
        </section>

        {/* Secondary Split: Benchmark Tearsheet Table + Verified Test Generation Panel */}
        <section className="grid grid-cols-1 gap-5 xl:grid-cols-12">
          <div className="xl:col-span-6">
            <BenchmarkTable
              strategies={activeTearsheet.strategies}
              isSample={!isLiveApi}
              repoDisplayName={activeTearsheet.display_name}
            />
          </div>
          <div className="xl:col-span-6">
            <TestGeneratorPanel cases={activeTearsheet.generation_cases} />
          </div>
        </section>

        {/* Footer */}
        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-200 pt-4 font-mono text-[11px] text-neutral-500">
          <span>
            ImpactLens · Deterministic AST + Dynamic Coverage Engine · Core executes 0 LLM calls
          </span>
          <span>
            {isLiveApi
              ? "Connected to FastAPI backend"
              : "Static Vercel mode: rendering precomputed sample_benchmark.json (is_sample: true)"}
          </span>
        </footer>
      </main>
    </div>
  );
}
