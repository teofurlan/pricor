import type { ColumnRole, ColumnState } from "../../shared/api/types";

export interface ParsedProposal {
  stage: string;
  role: ColumnRole;
  score: number;
  modelName: string;
  isUncalibrated: boolean;
  rationale?: string;
}

function getModelName(stage: string): string {
  const s = stage.toLowerCase();
  if (s.includes("laya")) return "Laya";
  if (s.includes("gemma")) return "Gemma";
  if (s.includes("heuristics")) return "automatic detection";
  return stage.charAt(0).toUpperCase() + stage.slice(1);
}

export function parseProposals(column: ColumnState): ParsedProposal[] {
  if (column.proposals && column.proposals.length > 0) {
    return column.proposals.map((p) => {
      const isUncalibrated = p.stage.toLowerCase().includes("gemma");
      return {
        stage: p.stage,
        role: p.role,
        score: p.score,
        modelName: getModelName(p.stage),
        isUncalibrated,
        rationale: p.rationale,
      };
    });
  }
  if (column.rationale) {
    const parts = column.rationale.split("|").map((s) => s.trim());
    const matched = parts
      .map((part): ParsedProposal | null => {
        const match = part.match(/^([a-z_]+):\s*([a-z_]+)\s*\((~?0?\.\d+)\)/i);
        if (!match) return null;
        const stage = match[1];
        const role = match[2].toLowerCase() as ColumnRole;
        const rawScore = match[3];
        const isUncalibrated = stage.toLowerCase().includes("gemma") || rawScore.startsWith("~");
        const numScore = parseFloat(rawScore.replace(/^~/, ""));
        return {
          stage,
          role,
          score: isNaN(numScore) ? 0.5 : numScore,
          modelName: getModelName(stage),
          isUncalibrated,
          rationale: part,
        };
      })
      .filter((m): m is ParsedProposal => m !== null);
    if (matched.length > 0) return matched;
  }
  if (column.score > 0 && column.role) {
    const isUncalibrated = (column.decided_by ?? "").toLowerCase().includes("gemma");
    return [
      {
        stage: column.decided_by ?? "heuristics",
        role: column.role,
        score: column.score,
        modelName: getModelName(column.decided_by ?? "heuristics"),
        isUncalibrated,
        rationale: column.rationale,
      },
    ];
  }
  return [];
}

export function getBestProposal(column: ColumnState): ParsedProposal | null {
  const proposals = parseProposals(column);
  if (proposals.length === 0) return null;
  return proposals.reduce((best, p) => (p.score > best.score ? p : best), proposals[0]);
}
