"use server";

import { revalidatePath } from "next/cache";
import { api } from "./api";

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
