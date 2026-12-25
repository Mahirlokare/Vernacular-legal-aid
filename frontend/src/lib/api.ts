import { isSupabaseConfigured, SUPABASE_PUBLISHABLE_KEY, SUPABASE_URL } from "./supabase";
import {
  answerBrowserQuestion,
  buildBrowserSummary,
  deleteBrowserDocument,
  extractBrowserComplaintFacts,
  getBrowserDocument,
  listBrowserDocuments,
  parsePdfInBrowser,
} from "./browserPdfEngine";
import {
  SAMPLE_COMPLAINT_FACTS,
  SAMPLE_DEADLINES,
  SAMPLE_DOC_ID,
  SAMPLE_PARAGRAPHS,
  SAMPLE_SUMMARY,
} from "./sampleFixture";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

const TOKEN_STORAGE_KEY = "nyayasetu_session_token";
const BROWSER_REMINDERS_KEY = "nyayasetu_browser_reminders_v1";
const LOCAL_RETENTION_MS = 24 * 60 * 60 * 1000;

let _backendHealthCache: { ok: boolean; checkedAt: number } | null = null;

export async function isBackendReachable(): Promise<boolean> {
  if (_backendHealthCache && Date.now() - _backendHealthCache.checkedAt < 15000) {
    return _backendHealthCache.ok;
  }
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 1800) : null;
  try {
    const resp = await fetch(`${API_BASE}/api/v1/health`, {
      signal: ctrl?.signal,
    });
    const ok = resp.ok;
    _backendHealthCache = { ok, checkedAt: Date.now() };
    return ok;
  } catch {
    _backendHealthCache = { ok: false, checkedAt: Date.now() };
    return false;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

export interface LanguageInfo {
  code: string;
  name: string;
  native_name: string;
  flores_code: string;
}

export interface DocumentStatusItem {
  document_id: string;
  filename: string;
  status: "pending" | "processing" | "ready" | "failed";
  page_count: number;
  ocr_pages: number[];
  error_message?: string | null;
  created_at: string;
}

export interface CitationItem {
  citation_id: string;
  source_document: string;
  page_number: number;
  paragraph_id: string;
  section_reference?: string | null;
  original_source_text: string;
  source_url: string;
  source_type: string;
  relevance_score: number;
}

export interface DisclaimerBlock {
  items: string[];
  referral_name: string;
  referral_helpline: string;
  referral_url: string;
}

export interface SummarySection {
  key: string;
  title: string;
  content: string;
  translated_content?: string | null;
  citations: CitationItem[];
}

export interface StructuredSummary {
  document_id: string;
  language: string;
  sections: SummarySection[];
  uncertainties_and_missing_info: string[];
  disclaimer: DisclaimerBlock;
}

export interface ExtractedParagraph {
  document_id: string;
  page_number: number;
  paragraph_id: string;
  order_index: number;
  original_text: string;
  extraction_method: string;
  ocr_confidence?: number | null;
  section_type: string;
  section_heading?: string | null;
}

export interface GroundingReport {
  original_answer: string;
  verified_answer: string;
  is_grounded: boolean;
  insufficient_evidence: boolean;
  answer_status?: "complete" | "partial" | "explicit_absence" | "insufficient_evidence" | "degraded_translation" | string;
  question_coverage?: number | null;
  missing_question_aspects?: string[];
  metrics_reliable?: boolean;
  requires_external_legal_info: boolean;
  external_legal_note?: string | null;
  removed_claims: string[];
  citation_completeness: number;
  citation_correctness: number;
  citation_precision: number;
}

export interface QAResponse {
  question: string;
  document_id?: string | null;
  language: string;
  answer: string;
  original_english_answer: string;
  needs_document_upload: boolean;
  insufficient_evidence: boolean;
  evidence_breakdown: {
    explicit_document_facts: string[];
    verified_external_sources: string[];
    inferred_or_uncertain: string[];
    cannot_be_determined: string[];
  };
  citations: CitationItem[];
  grounding?: GroundingReport | null;
  possible_next_steps: string[];
  disclaimer: DisclaimerBlock;
  translation_engine: string;
}

export interface ExtractedDateItem {
  date_id: string;
  document_id: string;
  original_expression: string;
  normalized_date?: string | null;
  category: string;
  associated_event: string;
  surrounding_sentence: string;
  page_number: number;
  paragraph_id: string;
  reason: string;
  trigger_event?: string | null;
  requires_external_verification: boolean;
  external_rule_reference?: string | null;
  duration?: string | null;
  reference_date?: string | null;
  responsible_party?: string | null;
  action?: string | null;
  interest_rate?: string | null;
  principal?: string | null;
  interest_end?: string | null;
  related_expressions?: string[];
  evidence?: Array<{ page_number: number; paragraph_id: string; text: string }>;
}

export interface ReminderItem {
  reminder_id: string;
  owner_id: string;
  document_id: string;
  date_id?: string | null;
  title: string;
  reminder_date: string;
  notes: string;
  confirmed_at: string;
}

export interface LegalAidResult {
  outcome: string;
  authority_name: string;
  applicable_rule: string;
  satisfied_criteria: string[];
  missing_or_uncertain_criteria: string[];
  plain_language_explanation: string;
  translated_explanation?: string | null;
  required_documents: string[];
  official_sources: string[];
  helpline: string;
  disclaimer: string;
}

export interface OppositePartyEntry {
  name: string;
  role: string;
  address: string;
  responsibility?: string;
}

export interface FieldProvenance {
  field: string;
  value: string;
  page_number: number;
  paragraph_id: string;
  confidence: number;
  verified: boolean;
}

export interface ExtractedComplaintFacts {
  document_id: string;
  suggested_fields: Record<string, string>;
  missing_required_fields: string[];
  opposite_parties?: OppositePartyEntry[];
  field_provenance?: Record<string, FieldProvenance>;
  financial_breakdown?: Record<string, string>;
  note: string;
}

export interface ComplaintDraft {
  draft_id: string;
  owner_id: string;
  template_id: string;
  document_id?: string | null;
  title: string;
  draft_text: string;
  confirmed_fields: Record<string, string>;
  opposite_parties?: OppositePartyEntry[];
  missing_fields: string[];
  unverified_assumptions: string[];
  is_preliminary: boolean;
  legally_reviewed: boolean;
  filed: boolean;
  official_portal: string;
  ejagriti_bundle_checklist: string[];
  updated_at: string;
}

const LOCAL_DRAFTS_KEY = "nyayasetu_saved_drafts_v1";

function loadLocalDrafts(): ComplaintDraft[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(LOCAL_DRAFTS_KEY);
    const drafts = raw ? (JSON.parse(raw) as ComplaintDraft[]) : [];
    const now = Date.now();
    const retained = drafts.filter((draft) => {
      const updated = Date.parse(draft.updated_at);
      const age = now - updated;
      return Number.isFinite(updated) && age >= 0 && age < LOCAL_RETENTION_MS;
    });
    if (retained.length !== drafts.length) {
      window.localStorage.setItem(LOCAL_DRAFTS_KEY, JSON.stringify(retained.slice(0, 20)));
    }
    return retained;
  } catch {
    return [];
  }
}

function loadBrowserReminders(): ReminderItem[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(BROWSER_REMINDERS_KEY);
    const reminders = raw ? (JSON.parse(raw) as ReminderItem[]) : [];
    const now = Date.now();
    const retained = reminders.filter((reminder) => {
      const confirmed = Date.parse(reminder.confirmed_at);
      const age = now - confirmed;
      return Number.isFinite(confirmed) && age >= 0 && age < LOCAL_RETENTION_MS;
    });
    if (retained.length !== reminders.length) {
      window.localStorage.setItem(BROWSER_REMINDERS_KEY, JSON.stringify(retained));
    }
    return retained;
  } catch {
    return [];
  }
}

function purgeLocalDrafts(docId: string): void {
  if (typeof window === "undefined") return;
  try {
    const list = loadLocalDrafts().filter((d) => d.document_id !== docId);
    window.localStorage.setItem(LOCAL_DRAFTS_KEY, JSON.stringify(list));
  } catch {
    // ignore storage errors
  }
}

function saveLocalDraft(draft: ComplaintDraft): void {
  if (typeof window === "undefined") return;
  try {
    const list = loadLocalDrafts().filter((d) => d.draft_id !== draft.draft_id);
    list.unshift(draft);
    window.localStorage.setItem(LOCAL_DRAFTS_KEY, JSON.stringify(list.slice(0, 20)));
  } catch {
    // ignore storage quota errors
  }
}

export async function ensureSessionToken(): Promise<string> {
  if (typeof window !== "undefined") {
    const existing = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (existing) return existing;
  }
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}/api/v1/auth/session`, { method: "POST" });
  } catch {
    throw new Error(
      `Unable to reach the document processing service (${API_BASE}). Please verify the backend server is running and try again.`
    );
  }
  if (!resp.ok) {
    throw new Error("Could not initialize a private session with the backend API.");
  }
  const data = await resp.json();
  if (typeof window !== "undefined") {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, data.session_token);
  }
  return data.session_token;
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await ensureSessionToken();
  const headers = new Headers(init.headers || {});
  headers.set("X-Session-Token", token);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new Error(
      `Unable to reach the document processing service (${API_BASE}). Please verify the backend server is running and try again.`
    );
  }
  if (resp.status === 401 && typeof window !== "undefined") {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    const freshToken = await ensureSessionToken();
    headers.set("X-Session-Token", freshToken);
    try {
      resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
    } catch {
      throw new Error(
        `Unable to reach the document processing service (${API_BASE}). Please verify the backend server is running and try again.`
      );
    }
  }

  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) msg = String(errBody.detail);
    } catch {
      // ignore JSON parse error
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

async function browserDates(docId: string) {
  const doc = getBrowserDocument(docId);
  if (!doc) throw new Error("Document not found in browser workspace.");
  return apiFetch<{ document_id: string; reference_date: string; items: ExtractedDateItem[]; note: string }>(
    "/api/v1/deadlines/extract-text",
    { method: "POST", body: JSON.stringify({
      document_id: docId,
      paragraphs: doc.paragraphs.map((p) => ({ ...p, extraction_method: "browser_pdfjs" })),
    }) }
  );
}

export const api = {
  getHealth: async () => {
    const resp = await fetch(`${API_BASE}/api/v1/health`);
    if (!resp.ok) throw new Error(`Backend unavailable (${resp.status})`);
    return resp.json() as Promise<{
      status: string;
      readiness?: string;
      llm_provider: string;
      translation_provider: string;
      embedding_provider: string;
      degraded_reasons?: string[];
    }>;
  },
  getLanguages: () => fetch(`${API_BASE}/api/v1/languages`).then((r) => r.json() as Promise<LanguageInfo[]>),
  getPrivacyDisclosure: () => fetch(`${API_BASE}/api/v1/privacy/disclosure`).then((r) => r.json()),
  listDocuments: async (): Promise<DocumentStatusItem[]> => {
    const browserDocs = listBrowserDocuments();
    if (!(await isBackendReachable())) {
      return browserDocs;
    }
    try {
      const serverDocs = await apiFetch<DocumentStatusItem[]>("/api/v1/documents");
      const seen = new Set(serverDocs.map((d) => d.document_id));
      return [...serverDocs, ...browserDocs.filter((d) => !seen.has(d.document_id))];
    } catch {
      return browserDocs;
    }
  },
  uploadDocument: async (file: File) => {
    if (await isBackendReachable()) {
      try {
        const fd = new FormData();
        fd.append("file", file);
        return await apiFetch<{
          document_id: string;
          filename: string;
          status: string;
          message: string;
          page_count: number;
          ocr_pages: number[];
          failed_pages?: number[];
          warnings?: string[];
        }>("/api/v1/documents/upload", { method: "POST", body: fd });
      } catch (err) {
        // Only fall back to browser engine on network outage, never bypass real PDF validation errors
        if (err instanceof Error && !err.message.includes("Unable to reach")) {
          throw err;
        }
      }
    }
    return parsePdfInBrowser(file);
  },
  deleteDocument: async (docId: string) => {
    if (docId.startsWith("doc_browser_")) {
      purgeLocalDrafts(docId);
      return { deleted: deleteBrowserDocument(docId), document_id: docId };
    }
    const result = await apiFetch<{ deleted: boolean; document_id: string }>(`/api/v1/documents/${docId}`, {
      method: "DELETE",
    });
    purgeLocalDrafts(docId);
    return result;
  },
  getSummary: async (docId: string, language: string) => {
    if (docId.startsWith("doc_browser_")) {
      let dates: ExtractedDateItem[] | undefined;
      try { dates = (await browserDates(docId)).items; } catch { /* Dates require the local service. */ }
      return buildBrowserSummary(docId, language, dates);
    }
    if (docId === SAMPLE_DOC_ID) {
      const notes = [...SAMPLE_SUMMARY.uncertainties_and_missing_info];
      if (language !== "en") {
        notes.push(
          "Static Sample Fixture is displayed in English when running without the FastAPI translation backend."
        );
      }
      return { ...SAMPLE_SUMMARY, language, uncertainties_and_missing_info: notes };
    }
    return apiFetch<StructuredSummary>(`/api/v1/documents/${docId}/summary?language=${encodeURIComponent(language)}`);
  },
  getParagraphs: async (docId: string, page?: number) => {
    if (docId.startsWith("doc_browser_")) {
      const bDoc = getBrowserDocument(docId);
      if (!bDoc) throw new Error("Document not found in browser workspace.");
      return page ? bDoc.paragraphs.filter((p) => p.page_number === page) : bDoc.paragraphs;
    }
    if (docId === SAMPLE_DOC_ID) {
      return page ? SAMPLE_PARAGRAPHS.filter((p) => p.page_number === page) : SAMPLE_PARAGRAPHS;
    }
    return apiFetch<ExtractedParagraph[]>(
      `/api/v1/documents/${docId}/paragraphs${page ? `?page=${page}` : ""}`
    );
  },
  askQuestion: async (payload: { question: string; document_id?: string | null; language: string; include_external_sources?: boolean }) => {
    if (payload.document_id && payload.document_id.startsWith("doc_browser_")) {
      return answerBrowserQuestion(payload.document_id, payload.question, payload.language);
    }
    // For any backend-uploaded document, NEVER fall back silently to sample fixtures or fake scores
    if (payload.document_id && payload.document_id !== SAMPLE_DOC_ID) {
      return await apiFetch<QAResponse>("/api/v1/qa/ask", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }

    // For general statutory lookup (no doc) try live FastAPI first, then optional Supabase external statutes
    if (!payload.document_id) {
      try {
        return await apiFetch<QAResponse>("/api/v1/qa/ask", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      } catch (localErr) {
        if (!isSupabaseConfigured) throw localErr;
      }
    }

    const qLower = payload.question.toLowerCase();
    const matchedSample =
      payload.document_id === SAMPLE_DOC_ID
        ? SAMPLE_PARAGRAPHS.filter((p) =>
            qLower.split(/\s+/).some((tok) => tok.length > 3 && p.original_text.toLowerCase().includes(tok))
          ).slice(0, 2)
        : [];

    let externalHits: Array<Record<string, string>> = [];
    if (isSupabaseConfigured) {
      try {
        const res = await fetch(`${SUPABASE_URL}/functions/v1/external-sources-search`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            apikey: SUPABASE_PUBLISHABLE_KEY,
            Authorization: `Bearer ${SUPABASE_PUBLISHABLE_KEY}`,
          },
          body: JSON.stringify({ query: payload.question }),
        });
        if (res.ok) {
          const j = await res.json();
          externalHits = j.results || [];
        }
      } catch {
        // ignore network error in static preview
      }
    }

    const citations: CitationItem[] = [
      ...matchedSample.map((p, idx) => ({
        citation_id: `sample_qa_${idx}`,
        source_document: SAMPLE_DOC_ID,
        page_number: p.page_number,
        paragraph_id: p.paragraph_id,
        section_reference: p.section_type,
        original_source_text: p.original_text,
        source_url: "",
        source_type: "user_document",
        relevance_score: 0.75,
      })),
      ...externalHits.slice(0, 2).map((h, idx) => ({
        citation_id: `ext_qa_${idx}`,
        source_document: h.provision_id || "indiacode",
        page_number: 1,
        paragraph_id: h.section_number || "Statute",
        section_reference: `${h.act_name} — ${h.section_number}`,
        original_source_text: `${h.act_name}, ${h.section_number} (${h.section_title}): ${h.section_text}`,
        source_url: h.source_url || "https://www.indiacode.nic.in",
        source_type: "external_legal_source",
        relevance_score: 0.75,
      })),
    ];

    const answerText =
      citations.length > 0
        ? citations.map((c) => c.original_source_text).join(" ")
        : "I could not find sufficient supporting information in the available document or verified external sources to answer this confidently.";

    return {
      question: payload.question,
      document_id: payload.document_id || null,
      language: payload.language,
      answer: answerText,
      original_english_answer: answerText,
      needs_document_upload: citations.length === 0 && !payload.document_id,
      insufficient_evidence: citations.length === 0,
      evidence_breakdown: {
        explicit_document_facts: matchedSample.map((p) => p.original_text),
        verified_external_sources: externalHits.slice(0, 2).map((h) => `${h.act_name} ${h.section_number}: ${h.section_text}`),
        inferred_or_uncertain: [
          payload.document_id === SAMPLE_DOC_ID
            ? "Static Sample Fixture keyword preview mode (connect FastAPI backend for full RAG & verification)."
            : "Supabase external statutory lookup mode (connect FastAPI backend for full grounded Q&A).",
        ],
        cannot_be_determined: [],
      },
      citations,
      grounding: null,
      possible_next_steps: [
        "Inspect the cited source paragraph(s) in the Evidence rail to verify exact wording.",
      ],
      disclaimer: SAMPLE_SUMMARY.disclaimer,
      translation_engine: payload.document_id === SAMPLE_DOC_ID ? "sample_fixture_preview" : "supabase_statute_lookup",
    } as QAResponse;
  },
  extractDeadlines: async (docId: string) => {
    if (docId.startsWith("doc_browser_")) {
      return browserDates(docId);
    }
    if (docId === SAMPLE_DOC_ID) {
      return {
        document_id: SAMPLE_DOC_ID,
        reference_date: "2026-12-10",
        items: SAMPLE_DEADLINES,
        note: "Extracted from Sample Consumer Judgment fixture. Verify all dates against the original court order.",
      };
    }
    return apiFetch<{ document_id: string; reference_date: string; items: ExtractedDateItem[]; note: string }>(
      "/api/v1/deadlines/extract",
      { method: "POST", body: JSON.stringify({ document_id: docId }) }
    );
  },
  confirmReminder: async (payload: { document_id: string; date_id?: string | null; title: string; reminder_date: string; notes: string; confirmed: boolean }) => {
    if (payload.document_id.startsWith("doc_browser_")) {
      if (!payload.confirmed) throw new Error("Explicit user confirmation is required.");
      const item: ReminderItem = {
        reminder_id: `br_rem_${Date.now()}`,
        owner_id: "browser_session",
        document_id: payload.document_id,
        date_id: payload.date_id || null,
        title: payload.title,
        reminder_date: payload.reminder_date,
        notes: payload.notes,
        confirmed_at: new Date().toISOString(),
      };
      if (typeof window !== "undefined") {
        const cur = loadBrowserReminders();
        cur.push(item);
        window.localStorage.setItem(BROWSER_REMINDERS_KEY, JSON.stringify(cur));
      }
      return item;
    }
    return apiFetch<ReminderItem>("/api/v1/deadlines/reminders/confirm", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },
  listReminders: async (docId?: string): Promise<ReminderItem[]> => {
    if (docId && docId.startsWith("doc_browser_")) {
      if (typeof window === "undefined") return [];
      const cur = loadBrowserReminders();
      return cur.filter((r) => r.document_id === docId);
    }
    return apiFetch<ReminderItem[]>(`/api/v1/deadlines/reminders${docId ? `?document_id=${encodeURIComponent(docId)}` : ""}`);
  },
  checkLegalAid: async (payload: {
    state_or_ut: string;
    court_forum: string;
    eligibility_category: string;
    annual_income_inr?: number | null;
    special_status?: string | null;
    language: string;
  }) => {
    try {
      return await apiFetch<LegalAidResult>("/api/v1/legal-aid/check", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    } catch (localErr) {
      // Do not mask backend validation or rule-engine errors with a second implementation.
      // The Supabase copy is used only when the FastAPI service is unreachable.
      const backendOffline =
        localErr instanceof Error && localErr.message.includes("Unable to reach");
      if (!backendOffline || !isSupabaseConfigured) throw localErr;
      const resp = await fetch(`${SUPABASE_URL}/functions/v1/legal-aid-check`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          apikey: SUPABASE_PUBLISHABLE_KEY,
          Authorization: `Bearer ${SUPABASE_PUBLISHABLE_KEY}`,
        },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) throw localErr;
      return resp.json() as Promise<LegalAidResult>;
    }
  },
  searchExternalStatutes: async (query: string) => {
    if (!isSupabaseConfigured) return { query, results: [] };
    const resp = await fetch(`${SUPABASE_URL}/functions/v1/external-sources-search`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        apikey: SUPABASE_PUBLISHABLE_KEY,
        Authorization: `Bearer ${SUPABASE_PUBLISHABLE_KEY}`,
      },
      body: JSON.stringify({ query }),
    });
    if (!resp.ok) throw new Error("Failed to search verified statutory provisions.");
    return resp.json() as Promise<{ query: string; results: Array<Record<string, string>> }>;
  },
  extractComplaintFacts: async (docId: string): Promise<ExtractedComplaintFacts> => {
    if (docId.startsWith("doc_browser_")) {
      return extractBrowserComplaintFacts(docId);
    }
    if (docId === SAMPLE_DOC_ID) {
      return {
        document_id: SAMPLE_DOC_ID,
        suggested_fields: SAMPLE_COMPLAINT_FACTS,
        missing_required_fields: ["grievance_summary", "requested_remedy"],
        opposite_parties: [
          {
            name: SAMPLE_COMPLAINT_FACTS.opposite_party_name || "Zenith Electronics Pvt. Ltd.",
            role: "Opposite Party",
            address: SAMPLE_COMPLAINT_FACTS.opposite_party_address || "",
          },
        ],
        field_provenance: {
          complainant_name: {
            field: "complainant_name",
            value: SAMPLE_COMPLAINT_FACTS.complainant_name,
            page_number: 1,
            paragraph_id: "p_1_002",
            confidence: 0.92,
            verified: false,
          },
          amount_paid_inr: {
            field: "amount_paid_inr",
            value: SAMPLE_COMPLAINT_FACTS.amount_paid_inr,
            page_number: 1,
            paragraph_id: "p_1_004",
            confidence: 0.92,
            verified: false,
          },
        },
        financial_breakdown: {
          product_price_inr: "42,500",
          refund_ordered_inr: "42,500",
          compensation_awarded_inr: "10,000",
          litigation_expenses_awarded_inr: "5,000",
        },
        note: "Candidate facts extracted from Sample Consumer Judgment fixture. Review and confirm before generating a draft.",
      };
    }
    try {
      return await apiFetch<ExtractedComplaintFacts>("/api/v1/complaints/extract-facts", {
        method: "POST",
        body: JSON.stringify({ document_id: docId }),
      });
    } catch {
      throw new Error(
        "Unable to retrieve suggested facts from this document. Please try again. If the problem continues, check the document processing service."
      );
    }
  },
  listComplaintDrafts: async (): Promise<ComplaintDraft[]> => {
    const localList = loadLocalDrafts();
    try {
      const serverList = await apiFetch<ComplaintDraft[]>("/api/v1/complaints");
      const seen = new Set(serverList.map((d) => d.draft_id));
      return [...serverList, ...localList.filter((d) => !seen.has(d.draft_id))];
    } catch {
      return localList;
    }
  },
  getComplaintDraft: async (draftId: string): Promise<ComplaintDraft> => {
    if (draftId.startsWith("local_")) {
      const found = loadLocalDrafts().find((d) => d.draft_id === draftId);
      if (!found) throw new Error("Saved local draft not found.");
      return found;
    }
    return apiFetch<ComplaintDraft>(`/api/v1/complaints/${draftId}`);
  },
  generateComplaintDraft: async (payload: {
    template_id?: string;
    document_id?: string | null;
    confirmed_by_user: boolean;
    confirmed_fields: Record<string, string>;
    opposite_parties?: OppositePartyEntry[];
  }) => {
    try {
      const created = await apiFetch<ComplaintDraft>("/api/v1/complaints/generate", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      saveLocalDraft(created);
      return created;
    } catch (err) {
      // Verified client-side preliminary Section 35 fallback when local FastAPI is not running.
      // A validation or access error from a running backend must reach the user.
      const offline = err instanceof Error && err.message.includes("Unable to reach");
      if (!offline || !payload.confirmed_by_user) throw err;
      const f = payload.confirmed_fields;
      const ops = (payload.opposite_parties || []).filter((op) => op.name.trim());
      const required = [
        "commission_level",
        "district_or_state_name",
        "complainant_name",
        "complainant_address",
        "opposite_party_name",
        "opposite_party_address",
        "product_or_service",
        "purchase_date",
        "amount_paid_inr",
        "grievance_summary",
        "cause_of_action_date",
        "requested_remedy",
      ];
      const missing = required.filter((k) => !String(f[k] || "").trim());
      const val = (k: string, label: string) => (String(f[k] || "").trim() ? f[k].trim() : `[MISSING: ${label}]`);
      const oppLines =
        ops.length >= 2
          ? ops.map(
              (op, idx) =>
                `Opposite Party No. ${idx + 1}: ${op.name.trim()}${op.role ? ` (${op.role.trim()})` : ""} — Address: ${op.address.trim() || "[MISSING: Address]"}`
            )
          : [`Opposite Party: ${val("opposite_party_name", "Opposite Party Name")} (${val("opposite_party_address", "Address")})`];
      const draftText = [
        "PRELIMINARY DRAFT — FOR INFORMATIONAL USE ONLY. NOT LEGALLY REVIEWED OR FILED.",
        "",
        `BEFORE THE ${(f.commission_level || "DISTRICT").toUpperCase()} CONSUMER DISPUTES REDRESSAL COMMISSION, ${val("district_or_state_name", "District/State Name")}`,
        `Consumer Complaint No. ______ of 20___`,
        "",
        `Complainant: ${val("complainant_name", "Complainant Name")} (${val("complainant_address", "Address")})`,
        ...oppLines,
        "",
        `1. Product/Service: ${val("product_or_service", "Product/Service")} purchased on ${val("purchase_date", "Purchase Date")} for Rs. ${val("amount_paid_inr", "Amount")}/-.`,
        `2. Grievance: ${val("grievance_summary", "Defect/Deficiency Summary")}`,
        `3. Cause of Action Date: ${val("cause_of_action_date", "Cause of Action Date")}`,
        `4. Relief Claimed: ${val("requested_remedy", "Requested Relief")}`,
        "",
        "Review with a qualified advocate or DLSA (NALSA Helpline: 15100) before filing on https://e-jagriti.gov.in.",
      ].join("\n");
      const localDraft: ComplaintDraft = {
        draft_id: `local_${Date.now()}`,
        owner_id: "browser_session",
        template_id: payload.template_id || "consumer_dispute_cpa2019_s35",
        document_id: payload.document_id || null,
        title: "Consumer Complaint Draft (Section 35, Consumer Protection Act, 2019)",
        draft_text: draftText,
        confirmed_fields: f,
        opposite_parties: ops,
        missing_fields: missing,
        unverified_assumptions: [],
        is_preliminary: true,
        legally_reviewed: false,
        filed: false,
        official_portal: "https://e-jagriti.gov.in",
        ejagriti_bundle_checklist: [
          "1. Index",
          "2. Proforma",
          "3. Synopsis & List of Dates",
          "4. Memo of Parties",
          "5. Consumer Complaint & Notarized Affidavit",
          "6. Annexures (Invoices, Chats, Notices)",
        ],
        updated_at: new Date().toISOString(),
      };
      saveLocalDraft(localDraft);
      return localDraft;
    }
  },
  updateComplaintDraft: async (draftId: string, draftText: string, confirmedFields?: Record<string, string>) => {
    if (draftId.startsWith("local_")) {
      const existing = loadLocalDrafts().find((d) => d.draft_id === draftId);
      if (!existing) throw new Error("Local draft not found.");
      const updated: ComplaintDraft = {
        ...existing,
        draft_text: draftText,
        confirmed_fields: confirmedFields ?? existing.confirmed_fields,
        updated_at: new Date().toISOString(),
      };
      saveLocalDraft(updated);
      return updated;
    }
    const updated = await apiFetch<ComplaintDraft>(`/api/v1/complaints/${draftId}`, {
      method: "PUT",
      body: JSON.stringify({ draft_text: draftText, confirmed_fields: confirmedFields }),
    });
    saveLocalDraft(updated);
    return updated;
  },
  downloadBlob: async (path: string, filename: string) => {
    const token = await ensureSessionToken();
    const resp = await fetch(`${API_BASE}${path}`, {
      headers: { "X-Session-Token": token },
    });
    if (!resp.ok) throw new Error("Download failed.");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
