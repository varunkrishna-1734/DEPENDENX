export type RiskLevel = "LOW" | "MEDIUM" | "HIGH";
export type Severity = "breaking" | "potentially_breaking" | "non_breaking" | "internal";
export type ImpactKind = "SOURCE" | "DIRECT" | "INDIRECT" | "NONE";
/** CONFIRMED = a reference to the changed element was found. POSSIBLE = may break. UNLIKELY = depends on the
 *  service but no use of the changed element was found. NONE = no dependency. */
export type Confidence = "CONFIRMED" | "POSSIBLE" | "UNLIKELY" | "NONE";

export interface Evidence {
  file: string;
  line: number;
  snippet: string;
}

export interface Change {
  id: string;
  service: string | null;
  kind: string;
  scope: string;
  scope_type: "http" | "event" | "db" | "config" | "internal";
  severity: Severity;
  title: string;
  description: string;
  old: string | null;
  new: string | null;
  file: string;
  line: number | null;
  sources: string[];
  confidence?: string;
}

export interface FileChange {
  path: string;
  status: "added" | "deleted" | "modified" | "renamed";
  service: string | null;
  additions: number;
  deletions: number;
  language: string;
  old: string;
  new: string;
  patch: string;
  truncated: boolean;
}

export interface ServiceImpact {
  id: string;
  name: string;
  impact: ImpactKind;
  confidence: Confidence;
  risk_level: RiskLevel;
  reason: string;
  evidence: Evidence[];
  via: string[];
  caused_by: string[];
}

export interface RiskFactor {
  key: string;
  label: string;
  weight: number;
  points: number;
  explanation: string;
}

export interface RiskAssessment {
  score: number;
  level: RiskLevel;
  factors: RiskFactor[];
  note: string;
}

export interface Contract {
  type: "http" | "event" | "db" | "config";
  key: string;
  file: string | null;
  line: number | null;
  detail: string;
}

export interface GraphNode {
  id: string;
  name: string;
  port: number | null;
  critical: boolean;
  impact: ImpactKind;
  confidence: Confidence;
  risk_level: RiskLevel;
  endpoints: number;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  kinds: string[];
  contracts: Contract[];
  status: "existing" | "added" | "removed";
  impacted: "CONFIRMED" | "POSSIBLE" | "NONE";
}

export interface DependencyGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface TestRecommendation {
  id: string;
  service: string;
  level: "unit" | "integration" | "contract" | "schema";
  title: string;
  description: string;
  priority: "P0" | "P1" | "P2";
  existing_test: string | null;
  command: string | null;
  reason: string;
}

export interface Remediation {
  service: string;
  title: string;
  file: string | null;
  before: string | null;
  after: string | null;
  note: string;
}

export interface Explanation {
  summary: string;
  impact_explanation: string;
  evidence: string[];
  potential_failures: string[];
  suggested_remediation: string[];
  generated_by: string;
}

export interface AnalysisResult {
  analysis_id: string;
  created_at: string;
  repository: { id: string; name: string; mode: string; scenario: string | null };
  changed_service: string | null;
  changed_services: string[];
  risk_level: RiskLevel;
  summary: {
    services_total: number;
    files_changed: number;
    changes_total: number;
    breaking: number;
    potentially_breaking: number;
    non_breaking: number;
    internal: number;
    affected_total: number;
    direct: number;
    indirect: number;
  };
  risk: RiskAssessment;
  changes: Change[];
  files: FileChange[];
  services: ServiceImpact[];
  affected_services: ServiceImpact[];
  dependency_graph: DependencyGraph;
  tests: TestRecommendation[];
  remediation: Remediation[];
  explanation: Explanation;
  recommendations: string[];
  notes: string[];
}

export interface Sample {
  id: string;
  title: string;
  description: string;
  kind: string;
  expected_risk: RiskLevel;
  changed_service: string;
}

export interface RepoInfo {
  repository_id: string;
  name: string;
  mode: string;
  services: { id: string; name: string }[];
  changed_files: { path: string; status: string; service: string | null }[];
  changed_services: string[];
}

export interface HistoryItem {
  analysis_id: string;
  created_at: string;
  repository: string;
  scenario: string | null;
  changed_services: string[];
  risk_level: RiskLevel;
  risk_score: number;
  changes_total: number;
  affected_total: number;
}

export interface DashboardData {
  totals: { analyses: number; high_risk: number; medium_risk: number; low_risk: number };
  latest: null | {
    analysis_id: string;
    created_at: string;
    risk_level: RiskLevel;
    risk_score: number;
    services_total: number;
    changes_total: number;
    affected_total: number;
    breaking: number;
    changed_services: string[];
    graph: DependencyGraph;
  };
  recent: HistoryItem[];
}

export interface CompareResult {
  a: HistoryItem;
  b: HistoryItem;
  score_delta: number;
  level_changed: boolean;
  services: { id: string; name: string; a: string; b: string; changed: boolean }[];
  changes_only_in_a: string[];
  changes_only_in_b: string[];
}
