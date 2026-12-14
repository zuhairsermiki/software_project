import { useEffect, useMemo, useState } from "react";
import {
  askQuestion,
  compareQuestion,
  downloadExport,
  extractFields,
  extractTable,
  flagAnswer,
  getConfig,
  getConversationHistory,
  getHistory,
  getLatestEvaluation,
  getRecord,
  previewUrl,
  reviewValues,
  saveConfig,
  selectPages,
  uploadDocument,
  type AppSettings,
  type DocumentSummary,
  type EvaluationConfiguration,
  type EvaluationReport,
  type HistoryRecord,
  type ReviewRecord,
  type SavedConversation,
} from "./api";

type Screen = "Hub" | "Pages" | "Ask QA" | "Compare" | "Metrics" | "Config";
type Comparison = {
  question: string;
  type: string;
  page_number: number;
  base: { answer: string; response_time_seconds: number };
  adapter: { answer: string; response_time_seconds: number };
};

const screens: Screen[] = ["Hub", "Pages", "Ask QA", "Compare", "Metrics", "Config"];
const pageTypes = ["All", "TAT-DQA", "PDF", "DOCX", "Images"];
const questionTypes = ["All", "Span", "Multi-span", "Count", "Arithmetic"];
const pixelPresets = [
  { label: "Low-Mem", value: 768 * 32 * 32 },
  { label: "Balanced", value: 1024 * 32 * 32 },
  { label: "Default", value: 1280 * 32 * 32 },
];
const suggestions = [
  "What is the invoice total?",
  "What tax amount is shown?",
  "Which date appears on this page?",
  "What are the listed line items?",
];

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "The request failed.";
}

function App() {
  const [screen, setScreen] = useState<Screen>("Hub");
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [conversationHistory, setConversationHistory] = useState<SavedConversation[]>([]);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [record, setRecord] = useState<HistoryRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pageNumber, setPageNumber] = useState(1);
  const [question, setQuestion] = useState("");
  const [comparisons, setComparisons] = useState<Comparison[]>([]);
  const [comparisonQuestion, setComparisonQuestion] = useState("");
  const [comparisonType, setComparisonType] = useState("Span");
  const [typeFilter, setTypeFilter] = useState("All");

  async function refreshHistory() {
    setDocuments(await getHistory());
  }

  async function refreshConversationHistory() {
    setConversationHistory(await getConversationHistory());
  }

  async function refreshRecord(id = record?.document_id) {
    if (!id) return;
    const updated = await getRecord(id);
    setRecord(updated);
    if (!updated.active_pages.includes(pageNumber)) {
      setPageNumber(updated.active_pages[0] ?? 1);
    }
  }

  async function runAction(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void Promise.all([getHistory(), getConfig(), getConversationHistory()])
      .then(([items, config, conversations]) => {
        setDocuments(items);
        setSettings(config);
        setConversationHistory(conversations);
      })
      .catch((caught: unknown) => setError(errorText(caught)));
  }, []);

  async function openDocument(id: string, destination: Screen = "Pages") {
    await runAction(async () => {
      setRecord(await getRecord(id));
      setScreen(destination);
    });
  }

  async function handleUpload(file: File | undefined) {
    if (!file) return;
    await runAction(async () => {
      const imported = await uploadDocument(file);
      await refreshHistory();
      setRecord(await getRecord(imported.document_id));
      setPageNumber(imported.active_pages[0] ?? 1);
      setScreen("Pages");
      setNotice(`Imported ${imported.filename} locally.`);
    });
  }

  async function submitQuestion(text = question) {
    if (!record || !text.trim()) return;
    await runAction(async () => {
      await askQuestion(record.document_id, pageNumber, text.trim());
      setQuestion(text);
      await refreshRecord(record.document_id);
      await refreshConversationHistory();
    });
  }

  async function runComparison(text = comparisonQuestion || question, type = comparisonType) {
    if (!record || !text.trim()) return;
    await runAction(async () => {
      const result = await compareQuestion(record.document_id, pageNumber, text.trim());
      const next = { ...result, question: text.trim(), type };
      setComparisons((previous) => [next, ...previous]);
      setComparisonQuestion(text);
      setScreen("Compare");
    });
  }

  async function saveReview(
    actions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
    tableActions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
  ) {
    if (!record) return;
    await runAction(async () => {
      const result = await reviewValues(record.document_id, actions, tableActions);
      await refreshRecord(record.document_id);
      await refreshHistory();
      setNotice(result.verified ? "All extracted values have been reviewed." : "Review saved; remaining values are unverified.");
    });
  }

  const activeDocument = record;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">LF</div>
          <div>
            <strong>Local Finance</strong>
            <span>Document Assistant</span>
          </div>
        </div>
        <div className="local-card">
          <span className="local-dot" />
          <div><strong>LOCAL ONLY</strong><small>Bound to 127.0.0.1</small></div>
        </div>
        <nav aria-label="Main navigation">
          {screens.map((item, index) => (
            <button
              className={`nav-item ${screen === item ? "active" : ""}`}
              key={item}
              onClick={() => setScreen(item)}
              type="button"
            >
              <span className="nav-index">0{index + 1}</span>{item}
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className="status-dot" />
          <span>On-device workflow</span>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <div className="eyebrow">FINANCIAL DOCUMENT WORKSPACE</div>
            <h1>{screen}</h1>
          </div>
          <div className="topbar-right">
            {settings && (
              <div className="model-chip">
                <span className="chip-dot" />
                <span>{settings.model_id.split("/").at(-1)} · NF4</span>
                <b>{settings.use_adapter ? "Adapter ON" : "Base model"}</b>
              </div>
            )}
            {activeDocument && (
              <button className="document-chip" onClick={() => setScreen("Pages")} type="button">
                {activeDocument.filename}
              </button>
            )}
          </div>
        </header>

        {(error || notice || busy) && (
          <div className={`feedback ${error ? "error" : notice ? "success" : "working"}`} role="status">
            {busy ? "Working locally…" : error || notice}
            {error && <button type="button" onClick={() => setError("")} aria-label="Dismiss error">×</button>}
          </div>
        )}

        {screen === "Hub" && (
          <HubScreen
            documents={documents}
            conversations={conversationHistory}
            onOpen={(id) => void openDocument(id)}
            onOpenConversation={(conversation) => {
              setQuestion(conversation.question);
              void openDocument(conversation.document_id, "Ask QA");
            }}
            onUpload={(file) => void handleUpload(file)}
          />
        )}
        {screen === "Pages" && (
          <PagesScreen
            record={record}
            settings={settings}
            onSelectPage={setPageNumber}
            selectedPage={pageNumber}
            onSelectionApplied={async (selected) => {
              if (!record) return;
              await runAction(async () => {
                await selectPages(record.document_id, selected.pages, selected.override);
                await refreshHistory();
                await refreshRecord(record.document_id);
                setNotice("Page selection updated. Previous extraction and review were cleared.");
              });
            }}
            onExtractFields={async () => {
              if (!record) return;
              await runAction(async () => {
                await extractFields(record.document_id, pageNumber);
                await refreshRecord(record.document_id);
                await refreshHistory();
                setNotice("Field extraction saved for human review.");
              });
            }}
            onExtractTable={async () => {
              if (!record) return;
              await runAction(async () => {
                await extractTable(record.document_id, pageNumber);
                await refreshRecord(record.document_id);
                await refreshHistory();
                setNotice("Table extraction saved for human review.");
              });
            }}
            onReview={saveReview}
            onExport={async (format, verified, table) => {
              if (!record) return;
              await runAction(async () => {
                await downloadExport(record.document_id, format, verified, table);
                setNotice(`${verified ? "Verified" : "Unverified"} ${table ? "table" : "field"} export downloaded.`);
              });
            }}
          />
        )}
        {screen === "Ask QA" && (
          <AskScreen
            record={record}
            pageNumber={pageNumber}
            onPageChange={setPageNumber}
            question={question}
            onQuestionChange={setQuestion}
            onAsk={(text) => void submitQuestion(text)}
            onCompare={(text) => void runComparison(text, "Span")}
            onFlag={async (answerId) => {
              if (!record) return;
              await runAction(async () => {
                await flagAnswer(record.document_id, answerId);
                await refreshRecord(record.document_id);
                await refreshConversationHistory();
                setNotice("Answer flagged for review.");
              });
            }}
            onCopy={async (text) => {
              await runAction(async () => {
                await navigator.clipboard.writeText(text);
                setNotice("Answer copied.");
              });
            }}
          />
        )}
        {screen === "Compare" && (
          <CompareScreen
            record={record}
            pageNumber={pageNumber}
            onPageChange={setPageNumber}
            question={comparisonQuestion}
            onQuestionChange={setComparisonQuestion}
            type={comparisonType}
            onTypeChange={setComparisonType}
            filter={typeFilter}
            onFilterChange={setTypeFilter}
            comparisons={comparisons}
            onCompare={() => void runComparison(comparisonQuestion, comparisonType)}
          />
        )}
        {screen === "Metrics" && <MetricsScreen />}
        {screen === "Config" && settings && (
          <ConfigScreen
            settings={settings}
              onSave={async (values) => {
              await runAction(async () => {
                const updated = await saveConfig(values);
                setSettings(updated);
                setNotice("Configuration applied locally.");
              });
            }}
          />
        )}
      </main>
    </div>
  );
}

function HubScreen({
  documents,
  conversations,
  onOpen,
  onOpenConversation,
  onUpload,
}: {
  documents: DocumentSummary[];
  conversations: SavedConversation[];
  onOpen: (id: string) => void;
  onOpenConversation: (conversation: SavedConversation) => void;
  onUpload: (file: File | undefined) => void;
}) {
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");
  const visible = useMemo(
    () =>
      documents.filter((item) => {
        const name = item.filename.toLowerCase();
        const typeMatches =
          filter === "All" ||
          (filter === "TAT-DQA" && name.includes("tat")) ||
          (filter === "PDF" && name.endsWith(".pdf")) ||
          (filter === "DOCX" && name.endsWith(".docx")) ||
          (filter === "Images" && /\.(png|jpe?g)$/.test(name));
        return typeMatches && name.includes(search.toLowerCase());
      }),
    [documents, filter, search],
  );

  return (
    <section className="screen-content">
      <div className="hero-card">
        <div>
          <div className="eyebrow light">PRIVATE DOCUMENT WORKSPACE</div>
          <h2>Review financial pages<br />with evidence in view.</h2>
          <p>Import a document, select pages and keep every result under human review.</p>
        </div>
        <div className="hero-meta">
          <div className="hero-stat"><strong>{documents.length}</strong><span>local documents</span></div>
          <label className="primary-button upload-button">
            <span>＋ Import document</span>
            <input
              type="file"
              accept=".png,.jpg,.jpeg,.pdf,.docx,.txt"
              onChange={(event) => {
                onUpload(event.target.files?.[0]);
                event.currentTarget.value = "";
              }}
            />
          </label>
        </div>
        <div className="hero-orbit orbit-one" />
        <div className="hero-orbit orbit-two" />
      </div>

      <div className="section-heading">
        <div><div className="eyebrow">SAVED Q&A</div><h2>Conversation history</h2></div>
        <span className="result-count">{conversations.length} saved exchanges</span>
      </div>
      {conversations.length === 0 ? (
        <div className="empty-state wide">
          <div className="empty-icon">↳</div>
          <h3>No saved conversations yet</h3>
          <p>Ask a question about an imported document. Its question and answer will be saved here on this device.</p>
        </div>
      ) : (
        <div className="conversation-history-grid">
          {conversations.map((item) => (
            <article className="saved-conversation card" key={item.answer_id}>
              <div className="saved-conversation-heading">
                <strong title={item.filename}>{item.filename}</strong>
                <span>PAGE {item.page_number}</span>
              </div>
              <p className="conversation-question">{item.question}</p>
              <p className="conversation-answer">{item.answer}</p>
              <div className="saved-conversation-footer">
                <span>{new Date(item.created_at).toLocaleString()}</span>
                <span>{(item.response_time_seconds * 1000).toFixed(0)} ms · {item.use_adapter ? "Adapter" : "Base"}</span>
                <button className="text-button" onClick={() => onOpenConversation(item)} type="button">
                  Open chat →
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      <div className="section-heading">
        <div><div className="eyebrow">LIBRARY</div><h2>Recent documents</h2></div>
        <label className="search-box">
          <span>⌕</span>
          <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search documents" />
        </label>
      </div>
      <div className="filter-row">
        {pageTypes.map((item) => (
          <button key={item} className={`filter-pill ${filter === item ? "selected" : ""}`} onClick={() => setFilter(item)} type="button">
            {item}
          </button>
        ))}
        <span className="result-count">{visible.length} shown</span>
      </div>
      <div className="document-grid">
        {visible.map((item) => (
          <article className="document-card" key={item.document_id}>
            <div className="document-card-top">
              <span className="file-icon">{item.filename.split(".").at(-1)?.toUpperCase().slice(0, 4)}</span>
              <span className={`status-tag ${item.status === "verified" ? "verified" : ""}`}>{item.status.replace("_", " ")}</span>
            </div>
            <h3 title={item.filename}>{item.filename}</h3>
            <p>{item.page_count} {item.page_count === 1 ? "page" : "pages"} · {item.active_pages.length} active</p>
            <div className="document-card-bottom">
              <span className="active-count">{item.active_pages.length}/{item.page_count} selected</span>
              <button className="text-button" onClick={() => onOpen(item.document_id)} type="button">Open pages →</button>
            </div>
          </article>
        ))}
        {visible.length === 0 && (
          <div className="empty-state">
            <div className="empty-icon">＋</div>
            <h3>No matching documents</h3>
            <p>Import a PNG, JPG, PDF, DOCX or TXT file to get started.</p>
          </div>
        )}
      </div>
    </section>
  );
}

function PagesScreen({
  record,
  settings,
  selectedPage,
  onSelectPage,
  onSelectionApplied,
  onExtractFields,
  onExtractTable,
  onReview,
  onExport,
}: {
  record: HistoryRecord | null;
  settings: AppSettings | null;
  selectedPage: number;
  onSelectPage: (page: number) => void;
  onSelectionApplied: (selection: { pages: number[]; override: boolean }) => void;
  onExtractFields: () => void;
  onExtractTable: () => void;
  onReview: (
    actions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
    tableActions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
  ) => void;
  onExport: (format: "json" | "csv", verified: boolean, table: boolean) => void;
}) {
  const [selected, setSelected] = useState<number[]>(record?.active_pages ?? []);
  const [override, setOverride] = useState(false);
  const maxPages = settings?.max_pages ?? 4;
  useEffect(() => setSelected(record?.active_pages ?? []), [record?.document_id, record?.active_pages.join(",")]);

  if (!record) return <EmptyPrompt title="Choose a document" detail="Import a file from Hub, then select pages to analyse." />;
  const active = record.active_pages.includes(selectedPage);
  const fieldVerified = record.review?.verified ?? false;
  const tableVerified = record.table_review?.verified ?? false;

  return (
    <section className="screen-content">
      <div className="content-title-row">
        <div><div className="eyebrow">PAGE PREPROCESSING</div><h2>{record.filename}</h2><p>{record.page_count} total pages · {record.active_pages.length} active</p></div>
        <span className="local-badge"><span className="local-dot" /> Local processing</span>
      </div>
      <div className="pages-layout">
        <div className="page-main card">
          <div className="card-heading">
            <div><span className="eyebrow">PAGE PREVIEW · 200 DPI</span><h3>Page {selectedPage}</h3></div>
            <span className="mini-tag">150 DPI analysis render</span>
          </div>
          {active ? (
            <img className="page-preview" src={previewUrl(record.document_id, selectedPage)} alt={`Preview of page ${selectedPage}`} />
          ) : (
            <div className="preview-placeholder">Select this page and apply the selection to render a preview.</div>
          )}
          <div className="page-actions">
            <button className="secondary-button" onClick={onExtractFields} disabled={!active} type="button">Extract fields</button>
            <button className="secondary-button" onClick={onExtractTable} disabled={!active} type="button">Extract table</button>
            <button
              className="primary-button"
              onClick={() => onSelectionApplied({ pages: selected, override })}
              disabled={selected.length === 0 || (selected.length > maxPages && !override)}
              type="button"
            >
              Apply page selection
            </button>
          </div>
        </div>
        <aside className="page-selector card">
          <div className="card-heading">
            <div><span className="eyebrow">ACTIVE PAGE SET</span><h3>Select pages</h3></div>
            <span className="count-badge">{selected.length}/{maxPages}</span>
          </div>
          <p className="muted small">The default processing cap is {maxPages} pages. Override only when needed.</p>
          <div className="page-list">
            {Array.from({ length: record.page_count }, (_, index) => index + 1).map((page) => (
              <label
                className={`page-select-row ${selected.includes(page) ? "checked" : ""}`}
                key={page}
                onClick={() => onSelectPage(page)}
              >
                <input
                  type="checkbox"
                  checked={selected.includes(page)}
                  onChange={() => setSelected((previous) =>
                    previous.includes(page) ? previous.filter((item) => item !== page) : [...previous, page],
                  )}
                />
                <span className="page-thumb">P{page.toString().padStart(2, "0")}</span>
                <span>Page {page}</span>
                {record.active_pages.includes(page) && <small>active</small>}
              </label>
            ))}
          </div>
          <label className="switch-row">
            <span><strong>Override page cap</strong><small>Selection remains explicit.</small></span>
            <input type="checkbox" checked={override} onChange={(event) => setOverride(event.target.checked)} />
          </label>
          {selected.length > maxPages && !override && <p className="inline-warning">Select at most {maxPages} pages or enable the override.</p>}
        </aside>
      </div>
      <ReviewPanel
        record={record}
        onReview={onReview}
        onExport={onExport}
        fieldVerified={fieldVerified}
        tableVerified={tableVerified}
      />
    </section>
  );
}

function ReviewPanel({
  record,
  onReview,
  onExport,
  fieldVerified,
  tableVerified,
}: {
  record: HistoryRecord;
  onReview: (
    actions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
    tableActions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>,
  ) => void;
  onExport: (format: "json" | "csv", verified: boolean, table: boolean) => void;
  fieldVerified: boolean;
  tableVerified: boolean;
}) {
  const fieldReview = record.review;
  const tableReview = record.table_review;
  if (!fieldReview && !tableReview) return null;

  return (
    <div className="review-section">
      <div className="section-heading compact">
        <div><div className="eyebrow">HUMAN VERIFICATION</div><h2>Review before export</h2></div>
        <span className={`status-tag ${fieldVerified && (!tableReview || tableVerified) ? "verified" : ""}`}>
          {fieldVerified && (!tableReview || tableVerified) ? "verified by human" : "review required"}
        </span>
      </div>
      {fieldReview && (
        <ReviewGroup
          title="Extracted fields"
          review={fieldReview}
          onAction={(action) => onReview(action, {})}
          onExport={onExport}
          table={false}
        />
      )}
      {tableReview && (
        <ReviewGroup
          title="Extracted table"
          review={tableReview}
          onAction={(action) => onReview({}, action)}
          onExport={onExport}
          table
        />
      )}
      <p className="safety-note">Extracted amounts must be reviewed by a person before real bookkeeping use. Original and corrected values are retained.</p>
    </div>
  );
}

function ReviewGroup({
  title,
  review,
  onAction,
  onExport,
  table,
}: {
  title: string;
  review: ReviewRecord;
  onAction: (actions: Record<string, { decision: "confirm" | "correct"; corrected_value?: unknown }>) => void;
  onExport: (format: "json" | "csv", verified: boolean, table: boolean) => void;
  table: boolean;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [reviewError, setReviewError] = useState("");
  useEffect(() => {
    setValues(
      Object.fromEntries(
        Object.entries(review.corrected_values).map(([key, value]) => [
          key,
          typeof value === "string" ? value : JSON.stringify(value),
        ]),
      ),
    );
  }, [review.corrected_values]);
  const reasons = new Map(review.flags.map((flag) => [flag.field, flag.reason]));

  function submit(field: string) {
    setReviewError("");
    const current = review.corrected_values[field];
    let correctedValue: unknown = values[field] ?? "";
    if (typeof current !== "string") {
      try {
        correctedValue = JSON.parse(correctedValue as string) as unknown;
      } catch {
        setReviewError(`Enter valid JSON for ${field} before confirming.`);
        return;
      }
    }
    const changed = JSON.stringify(correctedValue) !== JSON.stringify(current);
    onAction({
      [field]: changed
        ? { decision: "correct", corrected_value: correctedValue }
        : { decision: "confirm" },
    });
  }

  return (
    <article className="review-card card">
      <div className="card-heading">
        <div><span className="eyebrow">{table ? "TABLE REVIEW" : "FIELD REVIEW"}</span><h3>{title}</h3></div>
        <span className={`status-tag ${review.verified ? "verified" : ""}`}>{review.verified ? "confirmed" : "pending"}</span>
      </div>
      {review.flags.length > 0 && (
        <div className="flag-list">
          {review.flags.map((flag, index) => <div className="flag-item" key={`${flag.field}-${index}`}><strong>{flag.field}</strong><span>{flag.reason}</span></div>)}
        </div>
      )}
      <div className="review-fields">
        {Object.keys(review.corrected_values).map((field) => (
          <div className="review-field" key={field}>
            <label htmlFor={`${table ? "table" : "field"}-${field}`}>{field}</label>
            <div className="review-values">
              <span className="original-value" title="Original extracted value">{String(review.original_values[field] ?? "null")}</span>
              <input
                id={`${table ? "table" : "field"}-${field}`}
                value={values[field] ?? ""}
                onChange={(event) => setValues((previous) => ({ ...previous, [field]: event.target.value }))}
                aria-label={`Corrected ${field}`}
              />
              <button
                className={`confirm-button ${review.field_reviews[field]?.verified ? "done" : ""}`}
                onClick={() => submit(field)}
                type="button"
              >
                {review.field_reviews[field]?.verified ? "Reviewed" : "Confirm"}
              </button>
            </div>
            {reviewError && <p className="inline-warning" role="alert">{reviewError}</p>}
            {reasons.has(field) && <small className="field-reason">{reasons.get(field)}</small>}
          </div>
        ))}
      </div>
      <div className="export-row">
        <button className="text-button" onClick={() => onExport("json", false, table)} type="button">Download unverified JSON</button>
        <button className="text-button" onClick={() => onExport("csv", false, table)} type="button">Download unverified CSV</button>
        <button className="secondary-button" disabled={!review.verified} onClick={() => onExport("json", true, table)} type="button">Export verified JSON</button>
        <button className="secondary-button" disabled={!review.verified} onClick={() => onExport("csv", true, table)} type="button">Export verified CSV</button>
      </div>
    </article>
  );
}

function AskScreen({
  record,
  pageNumber,
  onPageChange,
  question,
  onQuestionChange,
  onAsk,
  onCompare,
  onFlag,
  onCopy,
}: {
  record: HistoryRecord | null;
  pageNumber: number;
  onPageChange: (page: number) => void;
  question: string;
  onQuestionChange: (question: string) => void;
  onAsk: (question: string) => void;
  onCompare: (question: string) => void;
  onFlag: (answerId: string) => void;
  onCopy: (text: string) => void;
}) {
  if (!record) return <EmptyPrompt title="Select a document first" detail="Open a local document from Hub to ask a page-grounded question." />;
  return (
    <section className="screen-content">
      <div className="content-title-row"><div><div className="eyebrow">DOCUMENT-GROUNDED QA</div><h2>Ask about the page</h2><p>Answers are generated locally from the selected document.</p></div><select value={pageNumber} onChange={(event) => onPageChange(Number(event.target.value))} aria-label="Question page">{record.active_pages.map((page) => <option key={page} value={page}>Page {page}</option>)}</select></div>
      <div className="qa-layout">
        <div className="qa-document card">
          <div className="card-heading"><div><span className="eyebrow">{record.filename}</span><h3>Page {pageNumber}</h3></div><span className="mini-tag">Source image</span></div>
          <img className="qa-preview" src={previewUrl(record.document_id, pageNumber)} alt={`Document page ${pageNumber}`} />
        </div>
        <div className="qa-panel card">
          <div className="eyebrow">ASK QA</div>
          <h3>What would you like to know?</h3>
          <div className="suggestion-list">
            {suggestions.map((item) => <button key={item} onClick={() => onQuestionChange(item)} type="button">{item}<span>↗</span></button>)}
          </div>
          <label className="question-input">
            <span>Your question</span>
            <textarea value={question} onChange={(event) => onQuestionChange(event.target.value)} placeholder="Ask a question answerable from this page…" rows={3} />
          </label>
          <div className="question-actions">
            <button className="primary-button" disabled={!question.trim()} onClick={() => onAsk(question)} type="button">Ask locally <span>→</span></button>
            <span className="muted small">No cloud requests</span>
          </div>
          <div className="qa-history">
            <div className="eyebrow">SAVED CONVERSATION · NEWEST FIRST</div>
            {record.qa_history.length === 0 ? (
              <p className="muted small">Questions and answers for this document will appear here.</p>
            ) : (
              [...record.qa_history].reverse().map((item) => (
                <article className="conversation-entry" key={item.answer_id}>
                  <div className="answer-meta">
                    <span>YOU · PAGE {item.page_number}</span>
                    <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
                  </div>
                  <p className="conversation-question">{item.question}</p>
                  <div className="answer-meta">
                    <span>ANSWER · {item.use_adapter ? "ADAPTER" : "BASE"}</span>
                    <span>{(item.response_time_seconds * 1000).toFixed(0)} ms</span>
                  </div>
                  <p className="conversation-answer">{item.answer}</p>
                  <div className="answer-actions">
                    <button className="text-button" onClick={() => onQuestionChange(item.question)} type="button">Reuse question</button>
                    <button className="text-button" onClick={() => onCopy(item.answer)} type="button">Copy answer</button>
                    <button className="text-button" disabled={item.flagged_for_review} onClick={() => onFlag(item.answer_id)} type="button">
                      {item.flagged_for_review ? "Flagged for review" : "Flag for review"}
                    </button>
                    <button className="text-button" onClick={() => onCompare(item.question)} type="button">Compare base</button>
                  </div>
                </article>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function CompareScreen({
  record,
  pageNumber,
  onPageChange,
  question,
  onQuestionChange,
  type,
  onTypeChange,
  filter,
  onFilterChange,
  comparisons,
  onCompare,
}: {
  record: HistoryRecord | null;
  pageNumber: number;
  onPageChange: (page: number) => void;
  question: string;
  onQuestionChange: (question: string) => void;
  type: string;
  onTypeChange: (type: string) => void;
  filter: string;
  onFilterChange: (type: string) => void;
  comparisons: Comparison[];
  onCompare: () => void;
}) {
  const visible = filter === "All" ? comparisons : comparisons.filter((item) => item.type === filter);
  const [evaluation, setEvaluation] = useState<EvaluationReport | null>(null);
  const [evaluationError, setEvaluationError] = useState("");
  useEffect(() => {
    void getLatestEvaluation()
      .then((result) => setEvaluation(result.available ? result.report : null))
      .catch((caught: unknown) => setEvaluationError(errorText(caught)));
  }, []);
  const scoredComparisons = evaluation
    ? evaluation.documents.base.flatMap((baseDocument) => {
        const adapterDocument = evaluation.documents.adapter.find(
          (item) => item.document_id === baseDocument.document_id,
        );
        const baseAnswer = baseDocument.predictions.questions[0];
        const adapterAnswer = adapterDocument?.predictions.questions[0];
        const baseScore = baseDocument.question_scores[0];
        const adapterScore = adapterDocument?.question_scores[0];
        if (!adapterDocument || !baseAnswer || !adapterAnswer || !baseScore || !adapterScore) {
          return [];
        }
        return [{
          documentId: baseDocument.document_id,
          filename: baseDocument.filename,
          question: baseAnswer.question,
          type: baseAnswer.type,
          expected: baseAnswer.expected,
          base: {
            answer: baseAnswer.predicted,
            exact: baseScore.exact_match,
            anls: baseScore.anls,
            seconds: baseDocument.question_times[0] ?? null,
          },
          adapter: {
            answer: adapterAnswer.predicted,
            exact: adapterScore.exact_match,
            anls: adapterScore.anls,
            seconds: adapterDocument.question_times[0] ?? null,
          },
        }];
      }).filter((item) => filter === "All" || item.type.toLowerCase() === filter.toLowerCase())
    : [];
  return (
    <section className="screen-content">
      <div className="content-title-row"><div><div className="eyebrow">A/B MODEL INSPECTOR</div><h2>Base model vs adapter</h2><p>Same page and question, sequential local inference.</p></div><span className="local-badge"><span className="local-dot" /> Local only</span></div>
      <div className="compare-runner card">
        <div className="compare-controls">
          <select value={pageNumber} onChange={(event) => onPageChange(Number(event.target.value))} disabled={!record} aria-label="Comparison page">
            {(record?.active_pages ?? []).map((page) => <option key={page} value={page}>Page {page}</option>)}
          </select>
          <select value={type} onChange={(event) => onTypeChange(event.target.value)} aria-label="Question type">
            {questionTypes.slice(1).map((item) => <option key={item}>{item}</option>)}
          </select>
        </div>
        <input value={question} onChange={(event) => onQuestionChange(event.target.value)} placeholder="Enter the same question for both configurations" />
        <button className="primary-button" disabled={!record || !question.trim()} onClick={onCompare} type="button">Run comparison</button>
      </div>
      <div className="section-heading compact">
        <div><div className="eyebrow">COMPARISON RESULTS</div><h2>Same input · two adapter states</h2></div>
        <div className="filter-row inline">
          <span className="muted small">Filter type</span>
          <select value={filter} onChange={(event) => onFilterChange(event.target.value)} aria-label="Filter comparison question type">
            {questionTypes.map((item) => <option key={item}>{item}</option>)}
          </select>
        </div>
      </div>
      {visible.length === 0 ? (
        <div className="empty-state wide"><h3>No comparison results yet</h3><p>Run a base/adapter comparison above. Ad-hoc answers are not scored without labelled ground truth.</p></div>
      ) : (
        visible.map((item, index) => (
          <div className="comparison-result card" key={`${item.question}-${index}`}>
            <div className="comparison-question"><span className="type-tag">{item.type}</span><strong>{item.question}</strong><small>Page {item.page_number} · correctness not scored (no label)</small></div>
            <div className="comparison-columns">
              <AnswerVariant label="Base Qwen3-VL-4B" result={item.base} />
              <AnswerVariant label="Qwen3-VL-4B + adapter" result={item.adapter} />
            </div>
          </div>
        ))
      )}
      <div className="section-heading compact">
        <div><div className="eyebrow">LABELLED EVALUATION</div><h2>Measured answers against ground truth</h2></div>
        <span className="muted small">Only available after an evaluation run</span>
      </div>
      {evaluationError ? (
        <div className="inline-warning" role="alert">{evaluationError}</div>
      ) : scoredComparisons.length === 0 ? (
        <div className="empty-state wide"><h3>No labelled comparison results yet</h3><p>Run the synthetic evaluation harness to compare answer correctness and latency for both adapter states.</p></div>
      ) : (
        scoredComparisons.map((item) => (
          <div className="comparison-result card" key={item.documentId}>
            <div className="comparison-question">
              <span className="type-tag">{item.type}</span>
              <strong>{item.question}</strong>
              <small>{item.filename} · expected: {item.expected || "unreadable / missing"}</small>
            </div>
            <div className="comparison-columns">
              <ScoredAnswerVariant label="Base Qwen3-VL-4B" result={item.base} />
              <ScoredAnswerVariant label="Qwen3-VL-4B + adapter" result={item.adapter} />
            </div>
          </div>
        ))
      )}
    </section>
  );
}

function AnswerVariant({
  label,
  result,
}: {
  label: string;
  result: { answer: string; response_time_seconds: number };
}) {
  return (
    <div className="answer-variant">
      <div className="variant-head"><strong>{label}</strong><span>{(result.response_time_seconds * 1000).toFixed(0)} ms</span></div>
      <p>{result.answer}</p>
    </div>
  );
}

function ScoredAnswerVariant({
  label,
  result,
}: {
  label: string;
  result: { answer: string | null; exact: boolean; anls: number; seconds: number | null };
}) {
  return (
    <div className="answer-variant">
      <div className="variant-head">
        <strong>{label}</strong>
        <span>{result.seconds === null ? "Not measured" : `${(result.seconds * 1000).toFixed(0)} ms`}</span>
      </div>
      <p>{result.answer ?? "No answer returned"}</p>
      <div className="scored-answer-meta">
        <span>{result.exact ? "Exact match" : "Mismatch"}</span>
        <span>ANLS {(result.anls * 100).toFixed(1)}%</span>
      </div>
    </div>
  );
}

function MetricsScreen() {
  const [report, setReport] = useState<EvaluationReport | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    void getLatestEvaluation()
      .then((result) => setReport(result.available ? result.report : null))
      .catch((caught: unknown) => setError(errorText(caught)));
  }, []);

  if (error) {
    return <EmptyPrompt title="Evaluation results unavailable" detail={error} />;
  }
  if (!report) {
    return (
      <section className="screen-content">
        <div className="content-title-row"><div><div className="eyebrow">EVALUATION & BENCHMARKS</div><h2>Measured results</h2><p>Only evaluation-harness measurements appear here.</p></div><span className="status-tag">No run recorded</span></div>
        <div className="metrics-empty card">
          <div className="metrics-mark">—</div>
          <h3>No measured evaluation results yet</h3>
          <p>Illustrative figures from the SRS wireframes are intentionally not shown as project results. Run the evaluation harness to populate exact match, ANLS, latency, memory and failure-case metrics.</p>
          <div className="not-verified">NOT VERIFIED · No real model evaluation has been run in this Codespace.</div>
        </div>
      </section>
    );
  }

  return (
    <section className="screen-content">
      <div className="content-title-row">
        <div>
          <div className="eyebrow">MEASURED EVALUATION · SYNTHETIC DATA ONLY</div>
          <h2>{report.dataset.name}</h2>
          <p>
            {report.dataset.documents_evaluated} / {report.dataset.documents_available} documents ·{" "}
            {report.dataset.qa_questions_evaluated} QA questions · {report.dataset.formats.join(", ")}
          </p>
        </div>
        <span className="status-tag">Run {new Date(report.generated_at).toLocaleString()}</span>
      </div>
      <div className="evaluation-config-grid">
        {(["base", "adapter"] as const).map((name) => (
          <EvaluationSummary key={name} name={name} configuration={report.configurations[name]} />
        ))}
      </div>
      <div className="evaluation-note">
        Results describe this synthetic set only and do not establish financial authority or accuracy on private documents.
        Offline network isolation: {report.offline_network_verification}.
      </div>
    </section>
  );
}

function EvaluationSummary({
  name,
  configuration,
}: {
  name: "base" | "adapter";
  configuration: EvaluationConfiguration;
}) {
  const percent = (value: number | null) =>
    value === null ? "Not measured" : `${(value * 100).toFixed(1)}%`;
  const seconds = (value: number | null) =>
    value === null ? "Not measured" : `${value.toFixed(2)} s`;
  const megabytes = (value: number | null) =>
    value === null ? "Not measured" : `${value.toFixed(1)} MB`;

  return (
    <article className="evaluation-config card">
      <div className="eyebrow">{name === "base" ? "ADAPTER OFF" : "ADAPTER ON"}</div>
      <h3>{name === "base" ? "Qwen3-VL-4B base" : "Qwen3-VL-4B + released adapter"}</h3>
      <div className="evaluation-metric-grid">
        <MetricTile label="Field exact match" value={percent(configuration.field_exact_match.overall.accuracy)} />
        <MetricTile label="Monetary amount" value={percent(configuration.monetary_amount_accuracy.accuracy)} />
        <MetricTile label="Date correctness" value={percent(configuration.date_accuracy.accuracy)} />
        <MetricTile label="Table row completeness" value={percent(configuration.table_completeness.rows.accuracy)} />
        <MetricTile label="Table column completeness" value={percent(configuration.table_completeness.columns.accuracy)} />
        <MetricTile label="Table cell completeness" value={percent(configuration.table_completeness.cells.accuracy)} />
        <MetricTile label="QA exact match" value={percent(configuration.qa.exact_match.accuracy)} />
        <MetricTile label="QA ANLS" value={percent(configuration.qa.anls_mean)} />
        <MetricTile label="Median document inference" value={seconds(configuration.latency.median_document_seconds)} />
        <MetricTile label="Median question inference" value={seconds(configuration.latency.median_question_seconds)} />
        <MetricTile label="Peak process RAM (sampled)" value={megabytes(configuration.memory.peak_ram_mb)} />
        <MetricTile label="Peak allocated VRAM" value={megabytes(configuration.memory.peak_vram_mb)} />
      </div>
      <h4>Question-type accuracy</h4>
      <div className="evaluation-type-list">
        {Object.entries(configuration.qa.by_type).map(([type, score]) => (
          <div className="detail-row" key={type}>
            <span>{type}</span>
            <span>{percent(score.exact_match.accuracy)} · ANLS {percent(score.anls_mean)}</span>
          </div>
        ))}
      </div>
      <h4>Per-field exact match</h4>
      <div className="evaluation-type-list">
        {Object.entries(configuration.field_exact_match.per_field).map(([field, score]) => (
          <div className="detail-row" key={field}>
            <span>{field}</span>
            <span>{score.correct}/{score.total} · {percent(score.accuracy)}</span>
          </div>
        ))}
      </div>
      <h4>Seeded failure cases</h4>
      <div className="evaluation-type-list">
        {Object.entries(configuration.failure_cases).map(([failure, score]) => (
          <div className="detail-row" key={failure}>
            <span>{failure.replaceAll("_", " ")} · {score.documents} docs</span>
            <span>
              Fields {percent(score.field_exact_match.accuracy)} · QA {percent(score.qa_exact_match.accuracy)} ·
              Validation {percent(score.validation_detection.accuracy)}
            </span>
          </div>
        ))}
        {Object.keys(configuration.failure_cases).length === 0 && <span className="muted small">No seeded failure cases in this run.</span>}
      </div>
    </article>
  );
}

function MetricTile({ label, value }: { label: string; value: string }) {
  return <div className="metric-tile"><span>{label}</span><strong>{value}</strong></div>;
}

function ConfigScreen({
  settings,
  onSave,
}: {
  settings: AppSettings;
  onSave: (
    settings: Partial<Pick<AppSettings, "use_adapter" | "max_new_tokens" | "max_pixels" | "max_pages">>,
  ) => void;
}) {
  const [useAdapter, setUseAdapter] = useState(settings.use_adapter);
  const [tokens, setTokens] = useState(settings.max_new_tokens);
  const [pixels, setPixels] = useState(settings.max_pixels);
  const [pages, setPages] = useState(settings.max_pages);
  useEffect(() => {
    setUseAdapter(settings.use_adapter);
    setTokens(settings.max_new_tokens);
    setPixels(settings.max_pixels);
    setPages(settings.max_pages);
  }, [settings]);
  return (
    <section className="screen-content">
      <div className="content-title-row"><div><div className="eyebrow">PIPELINE & ADAPTER</div><h2>Local configuration</h2><p>Changes apply to this local installation only.</p></div><button className="primary-button" onClick={() => onSave({ use_adapter: useAdapter, max_new_tokens: tokens, max_pixels: pixels, max_pages: pages })} type="button">Apply configuration</button></div>
      <div className="config-grid">
        <article className="config-card card config-model">
          <div className="eyebrow">FIXED STUDENT MODEL</div>
          <h3>{settings.model_id}</h3>
          <p>{settings.quantization}</p>
          <div className="config-tag-row"><span className="status-tag">Packed LoRA adapter · release v1.0; hyperparameters not verified</span><span className="status-tag">Local runtime</span></div>
          <div className="switch-row">
            <span><strong>Use packed adapter</strong><small>Toggle for base vs adapter inference.</small></span>
            <input type="checkbox" checked={useAdapter} onChange={(event) => setUseAdapter(event.target.checked)} />
          </div>
        </article>
        <article className="config-card card">
          <div className="eyebrow">GENERATION</div><h3>Response length</h3>
          <div className="range-value">{tokens} tokens</div>
          <input className="range-input" type="range" min="16" max="256" step="16" value={tokens} onChange={(event) => setTokens(Number(event.target.value))} />
          <div className="range-labels"><span>16 · short</span><span>256 · verbose</span></div>
          <p className="muted small">JSON extraction uses its separate, larger token limit.</p>
        </article>
        <article className="config-card card">
          <div className="eyebrow">IMAGE BUDGET</div><h3>Maximum pixels</h3>
          <div className="preset-row">
            {pixelPresets.map((preset) => (
              <button className={`preset-card ${pixels === preset.value ? "selected" : ""}`} key={preset.label} onClick={() => setPixels(preset.value)} type="button">
                <strong>{preset.label}</strong><small>{(preset.value / (32 * 32)).toLocaleString()} × 32²</small>
              </button>
            ))}
          </div>
          <label className="number-setting">Page cap<input type="number" min="1" max="100" value={pages} onChange={(event) => setPages(Number(event.target.value))} /></label>
        </article>
        <article className="config-card card">
          <div className="eyebrow">LOCAL DATA</div><h3>Storage & training status</h3>
          <div className="detail-row"><span>Data directory</span><code>{settings.data_directory}</code></div>
          <div className="detail-row"><span>Teacher cache</span><span>{settings.teacher_cache}</span></div>
          <div className="detail-row"><span>Cloud baseline</span><span>Disabled</span></div>
          <p className="muted small">The app does not run training or call a teacher service. Change the data directory with LOCAL_FINANCE_DATA_DIR before starting the backend.</p>
        </article>
      </div>
      <div className="privacy-banner"><span className="local-dot" /><span>Documents, questions, history and exports stay on this machine.</span></div>
    </section>
  );
}

function EmptyPrompt({ title, detail }: { title: string; detail: string }) {
  return <section className="screen-content"><div className="empty-state wide"><h3>{title}</h3><p>{detail}</p></div></section>;
}

export default App;
