import type { ImpactGraphEdge, ImpactGraphNode, NodeCategory } from "@/types/impactlens";

export interface PositionedNode extends ImpactGraphNode {
  x: number;
  y: number;
  width: number;
  height: number;
  column: number;
}

export interface PositionedEdge extends ImpactGraphEdge {
  id: string;
  pathD: string;
  labelX: number;
  labelY: number;
  isHighlighted: boolean;
}

export interface DagLayoutResult {
  width: number;
  height: number;
  nodes: PositionedNode[];
  edges: PositionedEdge[];
  columns: { index: number; title: string; x: number }[];
}

const NODE_W = 228;
const NODE_H = 58;
const COL_GAP = 104;
const ROW_GAP = 18;
const PAD_X = 28;
const PAD_TOP = 54;
const PAD_BOTTOM = 28;

const TEST_CATEGORY_ORDER: Record<NodeCategory, number> = {
  changed: 0,
  intermediate: 1,
  dynamic_cov: 2,
  static_fallback: 3,
  full_suite_fallback: 4,
  risk_sample: 5,
  pruned: 6,
};

export function computeDagLayout(
  rawNodes: ImpactGraphNode[],
  rawEdges: ImpactGraphEdge[],
  selectedNodeId: string | null,
  filterMode: "all" | "selected" | "dynamic_only"
): DagLayoutResult {
  const filteredNodes = rawNodes.filter((n) => {
    if (filterMode === "selected") {
      return n.category !== "pruned";
    }
    if (filterMode === "dynamic_only") {
      return n.category === "changed" || n.category === "dynamic_cov";
    }
    return true;
  });

  const visibleIds = new Set(filteredNodes.map((n) => n.id));
  const filteredEdges = rawEdges.filter(
    (e) => visibleIds.has(e.src_id) && visibleIds.has(e.dst_id)
  );

  const changedNodes = filteredNodes.filter((n) => n.category === "changed");
  const intermediateNodes = filteredNodes.filter((n) => n.category === "intermediate");
  const testNodes = filteredNodes
    .filter((n) => n.category !== "changed" && n.category !== "intermediate")
    .sort((a, b) => {
      const catDiff =
        (TEST_CATEGORY_ORDER[a.category] ?? 99) -
        (TEST_CATEGORY_ORDER[b.category] ?? 99);
      if (catDiff !== 0) return catDiff;
      return a.label.localeCompare(b.label);
    });

  // Group intermediate nodes into depth sub-columns if multi-hop
  const maxInterHop = intermediateNodes.reduce(
    (acc, n) => Math.max(acc, typeof n.distance === "number" && n.distance > 0 ? n.distance : 1),
    intermediateNodes.length > 0 ? 1 : 0
  );

  const columnBuckets: Map<number, ImpactGraphNode[]> = new Map();
  columnBuckets.set(0, changedNodes);

  for (const node of intermediateNodes) {
    const hop =
      typeof node.distance === "number" && node.distance > 0
        ? Math.min(node.distance, maxInterHop)
        : 1;
    const arr = columnBuckets.get(hop) ?? [];
    arr.push(node);
    columnBuckets.set(hop, arr);
  }

  const testColIndex = intermediateNodes.length > 0 ? maxInterHop + 1 : 1;
  columnBuckets.set(testColIndex, testNodes);

  const activeCols = Array.from(columnBuckets.keys()).sort((a, b) => a - b);
  const colIndexToCompact = new Map<number, number>();
  activeCols.forEach((rawCol, compactIdx) => {
    colIndexToCompact.set(rawCol, compactIdx);
  });

  const numCols = Math.max(activeCols.length, 2);
  const maxRows = Math.max(
    1,
    ...activeCols.map((c) => (columnBuckets.get(c) ?? []).length)
  );

  const contentHeight = maxRows * NODE_H + Math.max(0, maxRows - 1) * ROW_GAP;
  const totalHeight = PAD_TOP + contentHeight + PAD_BOTTOM;
  const totalWidth = PAD_X * 2 + numCols * NODE_W + Math.max(0, numCols - 1) * COL_GAP;

  const positionedNodes: PositionedNode[] = [];
  const nodeMap = new Map<string, PositionedNode>();
  const columns: { index: number; title: string; x: number }[] = [];

  for (const rawCol of activeCols) {
    const compactCol = colIndexToCompact.get(rawCol) ?? 0;
    const bucket = columnBuckets.get(rawCol) ?? [];
    const colX = PAD_X + compactCol * (NODE_W + COL_GAP);
    const colContentH = bucket.length * NODE_H + Math.max(0, bucket.length - 1) * ROW_GAP;
    const startY = PAD_TOP + Math.max(0, (contentHeight - colContentH) / 2);

    const colTitle =
      rawCol === 0
        ? "CHANGED SYMBOLS"
        : rawCol === testColIndex
          ? "TEST SUITE TARGETS"
          : maxInterHop > 1
            ? `CALL DEPTH +${rawCol}`
            : "INTERMEDIATE CALLERS";

    columns.push({ index: compactCol, title: colTitle, x: colX });

    bucket.forEach((node, rowIdx) => {
      const pNode: PositionedNode = {
        ...node,
        x: colX,
        y: startY + rowIdx * (NODE_H + ROW_GAP),
        width: NODE_W,
        height: NODE_H,
        column: compactCol,
      };
      positionedNodes.push(pNode);
      nodeMap.set(pNode.id, pNode);
    });
  }

  // Determine which nodes/edges belong to the selected node's reasoning chain
  const highlightedIds = new Set<string>();
  if (selectedNodeId && nodeMap.has(selectedNodeId)) {
    highlightedIds.add(selectedNodeId);
    const sel = nodeMap.get(selectedNodeId)!;
    // Trace shortest_path labels or forward/backward reachable edges in visible DAG
    const queue = [selectedNodeId];
    const seen = new Set<string>([selectedNodeId]);
    if (sel.category !== "changed") {
      // Walk from selected test/intermediate back toward changed symbols (dst_id direction)
      while (queue.length > 0) {
        const cur = queue.shift()!;
        for (const e of filteredEdges) {
          if (e.src_id === cur && !seen.has(e.dst_id)) {
            seen.add(e.dst_id);
            highlightedIds.add(e.dst_id);
            queue.push(e.dst_id);
          }
        }
      }
    } else {
      // Walk from changed symbol forward to impacted dependents
      while (queue.length > 0) {
        const cur = queue.shift()!;
        for (const e of filteredEdges) {
          if (e.dst_id === cur && !seen.has(e.src_id)) {
            seen.add(e.src_id);
            highlightedIds.add(e.src_id);
            queue.push(e.src_id);
          }
        }
      }
    }
  }

  // Edges in GraphDB are src_id (dependent/test) -> dst_id (dependency/changed symbol).
  // Visually draw impact propagation left-to-right: from dependency (dst_id) to dependent (src_id).
  const positionedEdges: PositionedEdge[] = [];
  for (const edge of filteredEdges) {
    const fromNode = nodeMap.get(edge.dst_id);
    const toNode = nodeMap.get(edge.src_id);
    if (!fromNode || !toNode) continue;

    const x1 = fromNode.x + fromNode.width;
    const y1 = fromNode.y + fromNode.height / 2;
    const x2 = toNode.x;
    const y2 = toNode.y + toNode.height / 2;

    const dx = Math.max(40, Math.abs(x2 - x1) * 0.48);
    const pathD = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;

    const isHighlighted =
      highlightedIds.size > 0 &&
      highlightedIds.has(fromNode.id) &&
      highlightedIds.has(toNode.id);

    positionedEdges.push({
      ...edge,
      id: `${edge.src_id}->${edge.dst_id}:${edge.edge_type}`,
      pathD,
      labelX: (x1 + x2) / 2,
      labelY: (y1 + y2) / 2,
      isHighlighted,
    });
  }

  return {
    width: totalWidth,
    height: totalHeight,
    nodes: positionedNodes,
    edges: positionedEdges,
    columns,
  };
}
