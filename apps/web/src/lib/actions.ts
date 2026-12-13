"use server";

import { revalidatePath } from "next/cache";
import { api, apiFetch, type CodingRound, type Comparison, type Contact, type MockGrade, type Offer, type OffersOut, type MockSession, type OutreachDraft, type OutreachKind, type Prefs, type PrefsOut, type Suggestions, type TitleFit, type Tuning, type TuningPreview } from "./api";

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

export async function trackJob(formData: FormData) {
  await api("/applications", json({ job_fingerprint: formData.get("fingerprint") }));
  revalidatePath("/", "layout");
}

export async function moveApplication(formData: FormData) {
  const id = formData.get("id");
  const to = formData.get("to");
  if (!to) return;
  await api(`/applications/${id}/transition`, json({ to, note: formData.get("note") || null }));
  revalidatePath("/", "layout");
}

export async function saveNotes(formData: FormData) {
  await api(`/applications/${formData.get("id")}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ notes: formData.get("notes") ?? "" }),
  });
  revalidatePath("/", "layout");
}

export type CrawlRun = { id: string; started_at: string; finished_at: string | null; discovered: number; updated: number; errors: Record<string, string>;
  progress?: { step?: string; source?: string | null; done?: number; total?: number; found?: number; at?: string } | null };

export async function crawlNow(): Promise<{ status: string }> {
  const res = await apiFetch("/crawl", { method: "POST" });
  return res.json().catch(() => ({ status: res.ok ? "started" : "failed" }));
}

export async function latestCrawl(): Promise<CrawlRun | null> {
  const res = await apiFetch("/crawl/runs");
  if (!res.ok) return null;
  const runs = (await res.json()) as CrawlRun[];
  return runs[0] ?? null;
}

export async function uploadResume(formData: FormData): Promise<{ error?: string }> {
  const file = formData.get("file");
  if (!(file instanceof File) || file.size === 0) return { error: "Choose a PDF first." };
  const body = new FormData();
  body.append("file", file);
  const res = await apiFetch(`/resume`, { method: "POST", body });
  if (!res.ok) return { error: (await res.json().catch(() => ({}))).detail ?? `Upload failed (${res.status})` };
  revalidatePath("/resume");
  return {};
}

export async function tailorJob(formData: FormData) {
  const fp = formData.get("fp");
  await api(`/jobs/${fp}/tailor`, { method: "POST" });
  revalidatePath(`/jobs/${fp}/apply`);
}

export async function acceptSuggestions(formData: FormData) {
  const fp = formData.get("fp");
  const accepted = formData.getAll("accept").map(Number);
  await api(`/jobs/${fp}/tailor/accept`, json({ accepted }));
  revalidatePath(`/jobs/${fp}/apply`);
}

export async function buildApplyPack(formData: FormData) {
  const fp = formData.get("fp");
  await api(`/jobs/${fp}/apply-pack`, { method: "POST" });
  revalidatePath(`/jobs/${fp}/apply`);
}

export async function savePreferences(prefs: Prefs): Promise<{ error?: string }> {
  const res = await apiFetch(`/preferences`, {
    method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(prefs),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = body.detail;
    return { error: Array.isArray(d) ? d.map((e: { loc: string[]; msg: string }) => `${e.loc.slice(-2).join(".")}: ${e.msg}`).join("; ") : String(d ?? res.status) };
  }
  revalidatePath("/", "layout");
  return {};
}

export async function suggestFromResume(): Promise<Suggestions | null> {
  const res = await apiFetch(`/preferences/suggest`, { method: "POST" });
  return res.ok ? res.json() : null;
}

export async function verifyBoard(ats: string, board: string): Promise<{ ok: boolean; jobs: number; error: string | null; board?: string }> {
  const q = new URLSearchParams({ ats, board });
  const res = await apiFetch(`/boards/verify?${q}`, { cache: "no-store" });
  return res.ok ? res.json() : { ok: false, jobs: 0, error: `check failed (${res.status})` };
}

export async function startFirstCrawl() {
  await apiFetch(`/crawl`, { method: "POST" });
  revalidatePath("/", "layout");
}

export async function acceptInbox(formData: FormData) {
  await api(`/inbox/${formData.get("id")}/accept`, { method: "POST" });
  revalidatePath("/tracker");
}

export async function dismissInbox(formData: FormData) {
  await api(`/inbox/${formData.get("id")}/dismiss`, { method: "POST" });
  revalidatePath("/tracker");
}

export async function testEmail(): Promise<{ ok: boolean; messages?: number; error?: string }> {
  const res = await apiFetch(`/email/test`, { method: "POST" });
  return res.json();
}

export async function syncEmail(): Promise<{ ok: boolean; text: string }> {
  const res = await apiFetch(`/email/sync`, { method: "POST" });
  const body = await res.json().catch(() => ({}));
  revalidatePath("/tracker");
  return res.ok
    ? { ok: true, text: `Checked ${body.checked ?? body.fetched} new emails, opened ${body.fetched} that look job-related: ${body.suggestions} suggested updates, ${body.alerts} job alerts.` }
    : { ok: false, text: String(body.detail ?? res.status) };
}

export async function prepMark(formData: FormData) {
  const app = formData.get("app"), idx = formData.get("idx");
  const done = formData.get("done") === "1";
  const rating = formData.get("rating") ? Number(formData.get("rating")) : null;
  await api(`/prep/plan/${app}/sessions/${idx}`, json({ done, rating }));
  revalidatePath("/prep");
}

export async function prepNewPlan(formData: FormData) {
  const app = formData.get("app");
  const d = formData.get("date");
  await api(`/prep/plan/${app}`, json({ interview_date: d || null }));
  revalidatePath("/prep");
}

export async function prepRoutineDone(formData: FormData) {
  await api("/prep/routine/done", json({ item_id: formData.get("item"), rating: Number(formData.get("rating")) }));
  revalidatePath("/prep");
}

export async function prepSetRoutine(formData: FormData) {
  const slots = [0, 1, 2, 3, 4].map((i) => ({
    weekday: Number(formData.get(`day${i}`)), category: String(formData.get(`cat${i}`) ?? ""), minutes: Number(formData.get(`min${i}`) || 45),
  })).filter((s) => s.category);
  await apiFetch(`/prep/routine`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(slots) });
  revalidatePath("/prep");
}

export async function prepQuestions(formData: FormData) {
  await apiFetch(`/prep/questions/${formData.get("app")}`, { method: "POST" });
  revalidatePath("/prep");
}

export async function prepDossier(formData: FormData) {
  await apiFetch(`/prep/dossier/${formData.get("app")}`, { method: "POST" });
  revalidatePath("/prep");
}

export async function getTitleFits(): Promise<TitleFit[]> {
  const res = await apiFetch(`/career/titles`, { cache: "no-store" });
  return res.ok ? res.json() : [];
}

export async function deepCompare(formData: FormData) {
  await apiFetch(`/jobs/${formData.get("fp")}/deep-compare`, { method: "POST" });
  revalidatePath(`/jobs/${formData.get("fp")}`);
}

export async function previewTuning(tuning: Tuning, exclude_keywords: string[]): Promise<TuningPreview | { error: string }> {
  const res = await apiFetch(`/tuning/preview`, json({ tuning, exclude_keywords }));
  return res.ok ? res.json() : { error: `preview failed (${res.status})` };
}

/** Save the Tuning page: merged into your saved preferences, then every job is rescored. */
export async function saveTuning(patch: { tuning: Tuning; search: Partial<Prefs["search"]> }): Promise<{ error?: string }> {
  const cur = (await api<PrefsOut>("/preferences")).preferences;
  return savePreferences({ ...cur, tuning: patch.tuning, search: { ...cur.search, ...patch.search } });
}

export async function searchReviews(formData: FormData) {
  const q = new URLSearchParams({ company: String(formData.get("company")), country: String(formData.get("country") ?? "") });
  await apiFetch(`/prep/reviews?${q}`, { method: "POST" });
  revalidatePath("/", "layout"); // the job page and the company page both show it
}

export async function searchAbout(formData: FormData) {
  const q = new URLSearchParams({ company: String(formData.get("company")), country: String(formData.get("country") ?? ""), fp: String(formData.get("fp") ?? "") });
  await apiFetch(`/prep/about?${q}`, { method: "POST" });
  revalidatePath("/", "layout"); // every job at this company, and its company page
}

export type ManualFields = { title: string; company: string; location: string; country: string | null };

/** Best guess at title / company / location from pasted job text (heuristic, or the LLM). */
export async function parseManual(text: string): Promise<ManualFields | { error: string }> {
  const res = await apiFetch(`/jobs/manual/parse`, json({ text }));
  return res.ok ? res.json() : { error: `couldn't read the text (${res.status})` };
}

export type Captured = ManualFields & { description: string; url: string };

/** Fill the Add-a-job form from a page sent by the "Add to JobRadar" button (saves nothing). */
export async function captureManual(body: { page_title: string; url: string; text: string }): Promise<Captured | { error: string }> {
  const res = await apiFetch(`/jobs/manual/capture`, json(body));
  return res.ok ? res.json() : { error: `couldn't read that page (${res.status})` };
}

/** Add a job you found yourself; on success, go to its page (which explains the miss). */
export async function addManual(body: Record<string, unknown>): Promise<{ error?: string; fingerprint?: string }> {
  const res = await apiFetch(`/jobs/manual`, json(body));
  if (!res.ok) {
    const b = await res.json().catch(() => ({}));
    return { error: typeof b.detail === "string" ? b.detail : `couldn't add it (${res.status})` };
  }
  const out = await res.json();
  revalidatePath("/", "layout");
  return { fingerprint: out.fingerprint };
}

/** "Watch this board": add a company board found by the diagnosis to your watchlist. */
export async function watchBoard(formData: FormData) {
  const ats = String(formData.get("ats")), board = String(formData.get("board"));
  const cur = (await api<PrefsOut>("/preferences")).preferences;
  const src = cur.sources[ats] ?? { enabled: true, boards: [] };
  const boards = Array.from(new Set([...(src.boards ?? []), board]));
  await savePreferences({ ...cur, sources: { ...cur.sources, [ats]: { ...src, enabled: true, boards } } });
  revalidatePath(`/jobs/${formData.get("fp")}`);
}

/** Add a title learned from jobs you saved to your search titles. */
export async function addSearchTitle(formData: FormData) {
  const title = String(formData.get("title") ?? "").trim();
  if (!title) return;
  const cur = (await api<PrefsOut>("/preferences")).preferences;
  if (!cur.search.titles.some((t) => t.toLowerCase() === title.toLowerCase())) {
    await savePreferences({ ...cur, search: { ...cur.search, titles: [...cur.search.titles, title] } });
  }
  revalidatePath("/", "layout");
}

/** Watch a board JobRadar found for a company you've seen. */
export async function watchSuggestedBoard(formData: FormData) {
  const ats = String(formData.get("ats")), board = String(formData.get("board"));
  const cur = (await api<PrefsOut>("/preferences")).preferences;
  const src = cur.sources[ats] ?? { enabled: true, boards: [] };
  const boards = Array.from(new Set([...(src.boards ?? []), board]));
  await savePreferences({ ...cur, sources: { ...cur.sources, [ats]: { ...src, enabled: true, boards } } });
  revalidatePath("/", "layout");
}

export async function dismissSuggestedBoard(formData: FormData) {
  await apiFetch(`/boards/suggestions/${encodeURIComponent(String(formData.get("key")))}/dismiss`, { method: "POST" });
  revalidatePath("/", "layout");
}

/** Add, change or clear (nulls) the salary of a job you added yourself. */
export async function setManualSalary(fp: string, body: { salary_min: number | null; salary_max: number | null; salary_currency: string | null }): Promise<{ error?: string }> {
  const res = await apiFetch(`/jobs/${fp}/salary`, { method: "PATCH", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!res.ok) {
    const b = await res.json().catch(() => ({}));
    return { error: typeof b.detail === "string" ? b.detail : `couldn't save (${res.status})` };
  }
  revalidatePath(`/jobs/${fp}`);
  revalidatePath("/", "layout");
  return {};
}

export async function saveCallNotes(fp: string, text: string): Promise<{ error?: string; at?: string }> {
  const res = await apiFetch(`/prep/call/${fp}/notes`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ text }) });
  if (!res.ok) return { error: `couldn't save (${res.status})` };
  return res.json();
}

const patch = (body: unknown): RequestInit => ({
  method: "PATCH",
  headers: { "content-type": "application/json" },
  body: JSON.stringify(body),
});

const text = (f: FormData, k: string) => String(f.get(k) ?? "").trim();

/** Contacts are sent whole: the form posts the current list as JSON plus the change. */
export async function saveContacts(formData: FormData) {
  const id = text(formData, "id");
  let contacts: Contact[] = JSON.parse(text(formData, "current") || "[]");
  const remove = formData.get("remove");
  if (remove != null) contacts = contacts.filter((_, i) => i !== Number(remove));
  else if (text(formData, "name"))
    contacts = [...contacts, { name: text(formData, "name"), role: text(formData, "role"), email: text(formData, "email"), phone: text(formData, "phone"), link: text(formData, "link") }];
  await api(`/applications/${id}/details`, patch({ contacts }));
  revalidatePath("/", "layout");
}

export async function setFollowUp(formData: FormData) {
  const id = text(formData, "id");
  const on = text(formData, "on");
  await api(`/applications/${id}/details`, patch(on && formData.get("clear") == null ? { follow_up_on: on } : { clear_follow_up: true }));
  revalidatePath("/", "layout");
}

export async function addLogEntry(formData: FormData) {
  const id = text(formData, "id");
  const body = text(formData, "text");
  if (!body) return;
  await api(`/applications/${id}/log`, json({ kind: text(formData, "kind") || "note", text: body, on: text(formData, "on") || null }));
  revalidatePath("/", "layout");
}

/** Change one entry you logged on a card's timeline (it keeps its place). */
export async function editLogEntry(formData: FormData) {
  const id = text(formData, "id"), index = text(formData, "index"), at = text(formData, "at"), body = text(formData, "text");
  if (!body) return;
  await api(`/applications/${id}/log/${index}`, { ...json({ kind: text(formData, "kind") || "note", text: body, on: text(formData, "on") || null, at }), method: "PUT" });
  revalidatePath("/", "layout");
}

/** Remove one entry you logged (the Delete button in the same form). */
export async function deleteLogEntry(formData: FormData) {
  const id = text(formData, "id"), index = text(formData, "index"), at = text(formData, "at");
  await api(`/applications/${id}/log/${index}?${new URLSearchParams({ at })}`, { method: "DELETE" });
  revalidatePath("/", "layout");
}

export async function addSalaryPoint(formData: FormData) {
  const num = (k: string) => { const v = text(formData, k).replace(/[^\d.]/g, ""); return v ? Number(v) : null; };
  const min = num("min"), max = num("max");
  if (min == null && max == null) return;
  await api("/salary/points", json({ title: text(formData, "title"), country: text(formData, "country"), min, max, currency: text(formData, "currency"), period: text(formData, "period") || "monthly", note: text(formData, "note") }));
  revalidatePath("/", "layout");
}

export async function deleteSalaryPoint(formData: FormData) {
  await api(`/salary/points/${text(formData, "id")}`, { method: "DELETE" });
  revalidatePath("/", "layout");
}

export async function findCompanyBoard(key: string): Promise<{ ats: string; board: string; jobs: number } | null> {
  const res = await apiFetch(`/companies/${encodeURIComponent(key)}/find-board`, { method: "POST" });
  return res.ok ? res.json() : null;
}

/** Save the weekly digest settings (only the notify section changes). */
export async function saveNotify(notify: Prefs["notify"]): Promise<{ error?: string }> {
  const cur = (await api<PrefsOut>("/preferences")).preferences;
  return savePreferences({ ...cur, notify });
}

/** Send the digest now to check the settings; it doesn't count as this week's. */
export async function sendTestDigest(): Promise<{ sent: boolean; reason: string }> {
  const res = await apiFetch(`/notify/test`, { method: "POST" });
  if (!res.ok) return { sent: false, reason: `couldn't send (${res.status})` };
  return res.json();
}

async function detail(res: Response): Promise<string> {
  const b = await res.json().catch(() => ({}));
  if (Array.isArray(b.detail)) return b.detail.map((e: { loc: string[]; msg: string }) => `${e.loc.slice(-1)[0]}: ${e.msg}`).join("; ");
  return typeof b.detail === "string" ? b.detail : `failed (${res.status})`;
}

/** Draft an outreach message; nothing is sent. */
export async function draftOutreach(fp: string, kind: OutreachKind, contact: string | null): Promise<OutreachDraft | { error: string }> {
  const res = await apiFetch(`/jobs/${fp}/outreach`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ kind, contact }) });
  return res.ok ? res.json() : { error: await detail(res) };
}

/** You sent it yourself: log it on the tracker card and set a follow-up date. */
export async function logOutreachSent(fp: string, kind: OutreachKind, subject: string, body: string): Promise<{ application_id: string; follow_up_on: string } | { error: string }> {
  const res = await apiFetch(`/jobs/${fp}/outreach/sent`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ kind, subject, body }) });
  if (!res.ok) return { error: await detail(res) };
  revalidatePath("/", "layout");
  return res.json();
}

export async function startMock(appId: string): Promise<MockSession | { error: string }> {
  const res = await apiFetch(`/prep/mock/${appId}`, { method: "POST" });
  return res.ok ? res.json() : { error: await detail(res) };
}

export async function answerMock(appId: string, index: number, answer: string): Promise<MockGrade | { error: string }> {
  const res = await apiFetch(`/prep/mock/${appId}/answer`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ index, answer }) });
  if (!res.ok) return { error: await detail(res) };
  revalidatePath("/prep");
  return res.json();
}

export async function startCoding(appId: string): Promise<CodingRound | { error: string }> {
  const res = await apiFetch(`/prep/coding/${appId}`, { method: "POST" });
  if (!res.ok) return { error: await detail(res) };
  revalidatePath(`/prep/coding/${appId}`);
  return res.json();
}

export async function submitCoding(appId: string, index: number, code: string, passed: number, minutes: number | null): Promise<CodingRound | { error: string }> {
  const res = await apiFetch(`/prep/coding/${appId}/attempt`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ index, code, passed, minutes }) });
  return res.ok ? res.json() : { error: await detail(res) };
}

export async function previewOffers(offers: Offer[]): Promise<Comparison | { error: string }> {
  const res = await apiFetch(`/offers/preview`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(offers) });
  return res.ok ? res.json() : { error: await detail(res) };
}

export async function saveOffers(offers: Offer[]): Promise<OffersOut | { error: string }> {
  const res = await apiFetch(`/offers`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(offers) });
  if (!res.ok) return { error: await detail(res) };
  revalidatePath("/offers");
  return res.json();
}

/** "Not for me" with a reason: hides the job (undo on its page). */
export async function markNotForMe(formData: FormData) {
  const fp = String(formData.get("fp"));
  await apiFetch(`/jobs/${encodeURIComponent(fp)}/feedback`, json({ reason: String(formData.get("reason")), note: String(formData.get("note") ?? "") }));
  revalidatePath("/", "layout");
}

export async function undoNotForMe(formData: FormData) {
  const fp = String(formData.get("fp"));
  await apiFetch(`/jobs/${encodeURIComponent(fp)}/feedback`, { method: "DELETE" });
  revalidatePath("/", "layout");
}

/** Apply a Tuning change suggested by your repeated "Not for me" reasons. */
export async function applyFeedbackSuggestion(formData: FormData) {
  await apiFetch("/feedback/suggestions/apply", json({ id: String(formData.get("id")) }));
  revalidatePath("/", "layout");
}

export type PasswordState = { source: "env" | "saved" | null; env: string };

export async function emailPasswordStatus(): Promise<PasswordState> {
  const res = await apiFetch(`/email/password`);
  return res.json();
}

// Write-only: the password goes to the API and is saved encrypted; it never comes back.
export async function saveEmailPassword(password: string): Promise<PasswordState & { error?: string }> {
  const res = await apiFetch(`/email/password`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify({ password }) });
  if (!res.ok) return { source: null, env: "", error: "Enter the whole app password." };
  return res.json();
}

export async function removeEmailPassword(): Promise<PasswordState> {
  const res = await apiFetch(`/email/password`, { method: "DELETE" });
  return res.json();
}
