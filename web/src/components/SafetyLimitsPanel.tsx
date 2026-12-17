"use client";

import React from "react";

export function SafetyLimitsPanel() {
  return (
    <section className="grid grid-cols-1 gap-5 md:grid-cols-2">
      <div className="rounded-2xl bg-[#FDF1EC] p-6">
        <h3 className="text-base font-bold text-neutral-900">
          Automatic Full-Suite Safety Fallbacks
        </h3>
        <p className="mt-1 text-xs text-neutral-600">
          ImpactLens refuses risky pruning whenever global runtime behavior may shift:
        </p>
        <ul className="mt-4 space-y-2.5 text-xs text-neutral-700">
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#C4000A]" />
            <span>
              <strong>Critical Config Edits:</strong> Changes to{" "}
              <code className="font-mono font-semibold">conftest.py</code>,{" "}
              <code className="font-mono font-semibold">pyproject.toml</code>,{" "}
              <code className="font-mono font-semibold">pytest.ini</code>,{" "}
              <code className="font-mono font-semibold">requirements*.txt</code>, or{" "}
              <code className="font-mono font-semibold">.github/workflows/*</code>.
            </span>
          </li>
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#C4000A]" />
            <span>
              <strong>Module-Level Changes:</strong> Top-level imports, module constants,
              decorators on existing functions, or deleted code outside function spans.
            </span>
          </li>
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-[#C4000A]" />
            <span>
              <strong>Signature Broadening:</strong> Parameter or return changes automatically
              expand static reverse-BFS traversal depth to ≥ 2 hops.
            </span>
          </li>
        </ul>
      </div>

      <div className="rounded-2xl border border-neutral-200 bg-white p-6">
        <h3 className="text-base font-bold text-neutral-900">
          Documented Blind Spots (LIMITATIONS.md)
        </h3>
        <p className="mt-1 text-xs text-neutral-500">
          Known limits mitigated by dynamic coverage and the 5% risk-weighted safety net:
        </p>
        <ul className="mt-4 space-y-2.5 text-xs text-neutral-700">
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-800" />
            <span>
              <strong>Dynamic Python Dispatch:</strong> Computed{" "}
              <code className="font-mono">getattr()</code>,{" "}
              <code className="font-mono">importlib</code>, and runtime monkeypatching cannot
              always be resolved via AST alone.
            </span>
          </li>
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-800" />
            <span>
              <strong>Embedded DSLs & External I/O:</strong> Inline Jinja/SQL strings, external
              JSON/YAML fixtures, and cross-process HTTP/gRPC calls require refreshed{" "}
              <code className="font-mono">cov-index</code> runs.
            </span>
          </li>
          <li className="flex items-start gap-2.5">
            <span className="mt-1 h-1.5 w-1.5 shrink-0 rounded-full bg-neutral-800" />
            <span>
              <strong>Equivalent Mutants:</strong> Semantically identical AST mutations can
              understate kill rates even when assertions are sound.
            </span>
          </li>
        </ul>
      </div>
    </section>
  );
}
