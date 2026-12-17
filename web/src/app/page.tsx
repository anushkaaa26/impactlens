"use client";

import React, { useEffect, useRef, useState } from "react";
import { BenchmarkTable } from "@/components/BenchmarkTable";
import { HeaderBar } from "@/components/HeaderBar";
import { ImpactGraph } from "@/components/ImpactGraph";
import { ReasoningInspector } from "@/components/ReasoningInspector";
import { SafetyLimitsPanel } from "@/components/SafetyLimitsPanel";
import { NavSection, SidebarNav } from "@/components/SidebarNav";
import { SummaryCards } from "@/components/SummaryCards";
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
  const [activeSection, setActiveSection] = useState<NavSection>("overview");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [loading, setLoading] = useState(true);
  const graphSectionRef = useRef<HTMLDivElement | null>(null);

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

  const handleTraceNode = (node: ImpactGraphNode) => {
    setSelectedNode(node);
    if (activeSection !== "overview" && activeSection !== "graph") {
      setActiveSection("graph");
    }
    setTimeout(() => {
      graphSectionRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }, 50);
  };

  if (loading || !activeTearsheet) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-[#FDF1EC] text-sm font-medium text-neutral-600">
        Loading ImpactLens dashboard…
      </main>
    );
  }

  const hybridMetric = activeTearsheet.strategies.find((s) =>
    s.strategy.includes("Hybrid")
  );
  const ciSavedPct = hybridMetric?.wall_clock_saved_pct ?? 90.0;

  return (
    <div className="min-h-screen bg-[#FDF1EC] p-3 sm:p-5 lg:p-7">
      {/* Floating Rounded App Window Shell (HoMS Dribbble structure) */}
      <div className="mx-auto flex max-w-[1380px] flex-col overflow-hidden rounded-[26px] bg-white shadow-[0_24px_65px_-18px_rgba(120,35,20,0.14)] lg:flex-row">
        <SidebarNav
          activeSection={activeSection}
          onSelectSection={setActiveSection}
          collapsed={sidebarCollapsed}
          onToggleCollapse={() => setSidebarCollapsed((c) => !c)}
          selectedRepo={selectedRepo}
          isLiveApi={isLiveApi}
        />

        <main className="flex-1 min-w-0 px-6 py-7 sm:px-8 lg:px-10">
          <HeaderBar
            selectedRepo={selectedRepo}
            onSelectRepo={handleSelectRepo}
            isLiveApi={isLiveApi}
            commitRange={activeTearsheet.commit_range}
            commitSummary={activeTearsheet.commit_summary}
            fallbackActive={activeTearsheet.fallback_full_suite}
            ciSavedPct={ciSavedPct}
            onJumpToSafety={() => setActiveSection("safety")}
          />

          <div className="mt-7 flex flex-col gap-8">
            {activeSection === "overview" && (
              <>
                <SummaryCards
                  tearsheet={activeTearsheet}
                  onTraceNode={handleTraceNode}
                />

                <div
                  ref={graphSectionRef}
                  className="grid grid-cols-1 gap-6 xl:grid-cols-12"
                >
                  <div className="xl:col-span-8">
                    <ImpactGraph
                      nodes={activeTearsheet.nodes}
                      edges={activeTearsheet.edges}
                      selectedNodeId={selectedNode?.id ?? null}
                      onSelectNode={(n) => setSelectedNode(n)}
                      bfsDepthUsed={activeTearsheet.bfs_depth_used}
                      hasSignatureChange={activeTearsheet.has_signature_change}
                    />
                  </div>
                  <div className="xl:col-span-4">
                    <ReasoningInspector
                      node={selectedNode}
                      fallbackFullSuite={activeTearsheet.fallback_full_suite}
                      fallbackReason={activeTearsheet.fallback_reason}
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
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
                </div>
              </>
            )}

            {activeSection === "graph" && (
              <div
                ref={graphSectionRef}
                className="grid grid-cols-1 gap-6 xl:grid-cols-12"
              >
                <div className="xl:col-span-8">
                  <ImpactGraph
                    nodes={activeTearsheet.nodes}
                    edges={activeTearsheet.edges}
                    selectedNodeId={selectedNode?.id ?? null}
                    onSelectNode={(n) => setSelectedNode(n)}
                    bfsDepthUsed={activeTearsheet.bfs_depth_used}
                    hasSignatureChange={activeTearsheet.has_signature_change}
                  />
                </div>
                <div className="xl:col-span-4">
                  <ReasoningInspector
                    node={selectedNode}
                    fallbackFullSuite={activeTearsheet.fallback_full_suite}
                    fallbackReason={activeTearsheet.fallback_reason}
                  />
                </div>
              </div>
            )}

            {activeSection === "benchmarks" && (
              <div className="flex flex-col gap-6">
                <SummaryCards
                  tearsheet={activeTearsheet}
                  onTraceNode={handleTraceNode}
                />
                <BenchmarkTable
                  strategies={activeTearsheet.strategies}
                  isSample={!isLiveApi}
                  repoDisplayName={activeTearsheet.display_name}
                />
              </div>
            )}

            {activeSection === "generator" && (
              <TestGeneratorPanel cases={activeTearsheet.generation_cases} />
            )}

            {activeSection === "safety" && <SafetyLimitsPanel />}

            <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-neutral-100 pt-5 text-xs text-neutral-400">
              <span>
                ImpactLens · Deterministic AST + Dynamic Coverage Engine (zero LLM calls in core selection)
              </span>
              <span>
                {isLiveApi
                  ? "Connected to local FastAPI engine"
                  : "Static preview rendering precomputed sample_benchmark.json (is_sample: true)"}
              </span>
            </footer>
          </div>
        </main>
      </div>
    </div>
  );
}
