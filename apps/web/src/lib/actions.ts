"use server";

import { revalidatePath } from "next/cache";
import { api, API_URL } from "./api";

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
