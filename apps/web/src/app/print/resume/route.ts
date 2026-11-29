import { API_URL } from "@/lib/api";

// Proxies the API's print-ready resume HTML so the browser never needs the API URL.
export async function GET() {
  const res = await fetch(`${API_URL}/resume.html`, { cache: "no-store" });
  return new Response(await res.text(), { status: res.status, headers: { "content-type": "text/html; charset=utf-8" } });
}
