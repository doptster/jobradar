import { API_URL } from "@/lib/api";

export async function GET(_: Request, { params }: { params: Promise<{ fp: string }> }) {
  const { fp } = await params;
  const res = await fetch(`${API_URL}/jobs/${encodeURIComponent(fp)}/resume.html`, { cache: "no-store" });
  return new Response(await res.text(), { status: res.status, headers: { "content-type": "text/html; charset=utf-8" } });
}
