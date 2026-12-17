export type RepoKey = "click" | "flask" | "rich" | "requests";

export type NodeCategory =
  | "changed"
  | "intermediate"
  | "dynamic_cov"
  | "static_fallback"
  | "risk_sample"
  | "full_suite_fallback"
  | "pruned";

export type ChangeType =
  | "body_only"
  | "signature_change"
  | "added"
  | "deleted"
  | "module_level"
  | "risk_sample"
  | "";

export interface ImpactGraphNode {
  id: string;
  label: string;
  file: string;
  kind: "module" | "class" | "function" | "test" | "symbol";
  category: NodeCategory;
  change_type?: ChangeType;
  selection_reason?: string | null;
  shortest_path?: string | null;
  distance?: number | null;
  fail_count?: number;
  avg_duration_ms?: number;
  line_span?: string;
}

export interface ImpactGraphEdge {
  src_id: string;
  dst_id: string;
  edge_type: "import" | "call" | "inherit" | "fixture" | "dynamic_cov";
  source: "static" | "dynamic";
}

export interface StrategyMetric {
  strategy: string;
  tests_selected_pct: number;
  mutant_recall_pct: number;
  wall_clock_saved_pct: number;
  indexing_overhead_ms: number;
  avg_runtime_ms: number;
}

export interface TestGenerationCase {
  id: string;
  decision: "ACCEPTED" | "REJECTED";
  target_symbol_id: string;
  target_function: string;
  target_file: string;
  target_snippet: string;
  provider: string;
  drafted_test_code: string;
  ast_call_verified: boolean;
  no_mock_verified: boolean;
  determinism_3x_passed: boolean;
  run_durations_ms: number[];
  mutants_tested: number;
  mutants_killed: number;
  killed_mutant_operator: string;
  killed_mutant_diff: string;
  rejection_reason?: string | null;
}

export interface RepoTearsheet {
  repo: RepoKey;
  display_name: string;
  commit_range: string;
  commit_summary: string;
  total_tests: number;
  selected_count: number;
  skipped_count: number;
  selection_pct: number;
  fallback_full_suite: boolean;
  fallback_reason: string | null;
  has_signature_change: boolean;
  bfs_depth_used: number;
  nodes: ImpactGraphNode[];
  edges: ImpactGraphEdge[];
  strategies: StrategyMetric[];
  generation_cases: TestGenerationCase[];
}

export interface SampleBenchmarkFile {
  is_sample: true;
  note: string;
  generated_at: string;
  repos: Record<RepoKey, RepoTearsheet>;
}
