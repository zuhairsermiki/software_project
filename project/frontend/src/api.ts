export interface DocumentSummary {
  document_id: string;
  filename: string;
  page_count: number;
  active_pages: number[];
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SavedConversation {
  answer_id: string;
  document_id: string;
  filename: string;
  question: string;
  answer: string;
  page_number: number;
  response_time_seconds: number;
  use_adapter: boolean;
  flagged_for_review: boolean;
  created_at: string;
}

export interface AppSettings {
  use_adapter: boolean;
  max_new_tokens: number;
  max_pixels: number;
  max_pages: number;
  model_id: string;
  quantization: string;
  processing: string;
  data_directory: string;
  teacher_cache: string;
}

export interface HistoryRecord extends DocumentSummary {
  fields: Record<string, unknown> | null;
  table: {
    values: Record<string, unknown>;
    flags: Array<{ field: string; reason: string }>;
  } | null;
  review: ReviewRecord | null;
  table_review: ReviewRecord | null;
  qa_history: Array<{
    answer_id: string;
    question: string;
    answer: string;
    page_number: number;
    response_time_seconds: number;
    use_adapter: boolean;
    flagged_for_review: boolean;
    created_at: string;
  }>;
}

export interface ReviewRecord {
  original_values: Record<string, unknown>;
  corrected_values: Record<string, unknown>;
  flags: Array<{ field: string; reason: string }>;
  field_reviews: Record<
    string,
    { original_value: unknown; corrected_value: unknown; decision: string; verified: boolean }
  >;
  verified: boolean;
}

export interface MetricRatio {
  correct: number;
  total: number;
  accuracy: number | null;
}

export interface EvaluationConfiguration {
  field_exact_match: {
    overall: MetricRatio;
    per_field: Record<string, MetricRatio>;
  };
  monetary_amount_accuracy: MetricRatio;
  date_accuracy: MetricRatio;
  table_completeness: {
    rows: MetricRatio;
    columns: MetricRatio;
    cells: MetricRatio;
  };
  qa: {
    exact_match: MetricRatio;
    anls_mean: number | null;
    by_type: Record<string, { exact_match: MetricRatio; anls_mean: number | null }>;
  };
  latency: {
    median_document_seconds: number | null;
    median_question_seconds: number | null;
  };
  memory: {
    peak_ram_mb: number | null;
    peak_vram_mb: number | null;
    ram_samples: number;
    vram_samples: number;
  };
  failure_cases: Record<
    string,
    {
      documents: number;
      field_exact_match: MetricRatio;
      qa_exact_match: MetricRatio;
      validation_detection: MetricRatio;
    }
  >;
}

export interface EvaluationReport {
  generated_at: string;
  dataset: {
    name: string;
    synthetic: boolean;
    documents_available: number;
    documents_evaluated: number;
    qa_questions_evaluated: number;
    formats: string[];
  };
  model: {
    id: string;
    quantization: string;
    adapter_release: string;
  };
  offline_network_verification: string;
  configurations: Record<"base" | "adapter", EvaluationConfiguration>;
  documents: Record<"base" | "adapter", EvaluationDocument[]>;
}

export interface EvaluationDocument {
  document_id: string;
  filename: string;
  predictions: {
    questions: Array<{
      question: string;
      expected: string;
      predicted: string | null;
      type: string;
    }>;
  };
  question_scores: Array<{
    type: string;
    exact_match: boolean;
    anls: number;
  }>;
  question_times: number[];
}

export interface LatestEvaluation {
  available: boolean;
  report: EvaluationReport | null;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "/api";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, init);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      message = body.detail ?? message;
    } catch {
      // The response may be a non-JSON server error.
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export function getHistory(): Promise<DocumentSummary[]> {
  return request("/history");
}

export function getConversationHistory(): Promise<SavedConversation[]> {
  return request("/history/conversations");
}

export function getRecord(id: string): Promise<HistoryRecord> {
  return request(`/history/${encodeURIComponent(id)}`);
}

export function getConfig(): Promise<AppSettings> {
  return request("/config");
}

export function getLatestEvaluation(): Promise<LatestEvaluation> {
  return request("/evaluations/latest");
}

export function saveConfig(
  settings: Partial<Pick<AppSettings, "use_adapter" | "max_new_tokens" | "max_pixels" | "max_pages">>,
): Promise<AppSettings> {
  return request("/config", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
}

export async function uploadDocument(file: File): Promise<DocumentSummary & { processing: string }> {
  const data = new FormData();
  data.append("file", file);
  return request("/documents", { method: "POST", body: data });
}

export function previewUrl(documentId: string, pageNumber: number): string {
  return `${API_BASE}/documents/${encodeURIComponent(documentId)}/pages/${pageNumber}/preview`;
}

export function selectPages(
  id: string,
  selectedPages: number[],
  overridePageCap: boolean,
): Promise<{ document_id: string; page_count: number; active_pages: number[]; status: string }> {
  return request(`/documents/${encodeURIComponent(id)}/pages/select`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      selected_pages: selectedPages,
      override_page_cap: overridePageCap,
    }),
  });
}

export function askQuestion(
  id: string,
  pageNumber: number,
  question: string,
): Promise<{
  answer_id: string;
  answer: string;
  page_number: number;
  response_time_seconds: number;
  use_adapter: boolean;
}> {
  return request(`/documents/${encodeURIComponent(id)}/questions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page_number: pageNumber, question }),
  });
}

export function compareQuestion(
  id: string,
  pageNumber: number,
  question: string,
): Promise<{
  page_number: number;
  base: { answer: string; response_time_seconds: number };
  adapter: { answer: string; response_time_seconds: number };
}> {
  return request(`/documents/${encodeURIComponent(id)}/questions/compare`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page_number: pageNumber, question }),
  });
}

export function flagAnswer(id: string, answerId: string): Promise<void> {
  return request(`/documents/${encodeURIComponent(id)}/questions/flag`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ answer_id: answerId }),
  });
}

export function extractFields(id: string, pageNumber: number): Promise<unknown> {
  return request(`/documents/${encodeURIComponent(id)}/extract`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page_number: pageNumber }),
  });
}

export function extractTable(id: string, pageNumber: number): Promise<unknown> {
  return request(`/documents/${encodeURIComponent(id)}/tables/extract`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ page_number: pageNumber }),
  });
}

export function reviewValues(
  id: string,
  actions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
  tableActions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
): Promise<{ status: string; verified: boolean }> {
  return request(`/documents/${encodeURIComponent(id)}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actions, table_actions: tableActions }),
  });
}

export async function downloadExport(
  id: string,
  format: "json" | "csv",
  verified: boolean,
  table = false,
): Promise<void> {
  const endpoint = table ? "tables/export" : "export";
  const response = await fetch(`${API_BASE}/documents/${encodeURIComponent(id)}/${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ format, verified }),
  });
  if (!response.ok) {
    const body = (await response.json()) as { detail?: string };
    throw new Error(body.detail ?? `Export failed (${response.status})`);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = response.headers.get("content-disposition")?.match(/filename="?([^";]+)"?/)?.[1]
    ?? `finance-export.${format}`;
  anchor.click();
  URL.revokeObjectURL(url);
}
