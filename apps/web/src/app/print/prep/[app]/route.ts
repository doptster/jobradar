import { API_URL } from "@/lib/api";

// Calendar file for a prep plan (import into Google Calendar, Outlook, Apple Calendar).
export async function GET(_: Request, { params }: { params: Promise<{ app: string }> }) {
  const { app } = await params;
  const res = await fetch(`${API_URL}/prep/plan/${encodeURIComponent(app)}/ics`, { cache: "no-store" });
  return new Response(await res.text(), {
    status: res.status,
    headers: { "content-type": "text/calendar; charset=utf-8", "content-disposition": 'attachment; filename="jobradar-prep.ics"' },
  });
}
