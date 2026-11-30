"use server";

import { revalidatePath } from "next/cache";
import { api, API_URL, type Prefs, type Suggestions } from "./api";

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

export async function crawlNow() {
  await api("/crawl", { method: "POST" });
  revalidatePath("/");
}

export async function uploadResume(formData: FormData): Promise<{ error?: string }> {
  const file = formData.get("file");
  if (!(file instanceof File) || file.size === 0) return { error: "Choose a PDF first." };
  const body = new FormData();
  body.append("file", file);
  const res = await fetch(`${API_URL}/resume`, { method: "POST", body });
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
  const res = await fetch(`${API_URL}/preferences`, {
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
  const res = await fetch(`${API_URL}/preferences/suggest`, { method: "POST" });
  return res.ok ? res.json() : null;
}

export async function verifyBoard(ats: string, board: string): Promise<{ ok: boolean; jobs: number; error: string | null }> {
  const q = new URLSearchParams({ ats, board });
  const res = await fetch(`${API_URL}/boards/verify?${q}`, { cache: "no-store" });
  return res.ok ? res.json() : { ok: false, jobs: 0, error: `check failed (${res.status})` };
}

export async function startFirstCrawl() {
  await fetch(`${API_URL}/crawl`, { method: "POST" });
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
  const res = await fetch(`${API_URL}/email/test`, { method: "POST" });
  return res.json();
}

export async function syncEmail(): Promise<{ ok: boolean; text: string }> {
  const res = await fetch(`${API_URL}/email/sync`, { method: "POST" });
  const body = await res.json().catch(() => ({}));
  revalidatePath("/tracker");
  return res.ok
    ? { ok: true, text: `Read ${body.fetched} emails: ${body.suggestions} suggested updates, ${body.alerts} job alerts.` }
    : { ok: false, text: String(body.detail ?? res.status) };
}
