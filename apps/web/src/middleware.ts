import { NextResponse, type NextRequest } from "next/server";

// JobRadar needs your resume before anything else: titles, fit and gaps all come from it.
// Until one is uploaded, every page redirects to the setup wizard.
const API_URL = process.env.JOBRADAR_API_URL ?? "http://localhost:8000";
const OPEN = [/^\/welcome/, /^\/print\//, /^\/_next\//, /^\/favicon/, /\.(svg|png|ico|txt)$/];

// "What's new since your last visit": jr_seen is the time of your latest page view. A gap of
// more than 10 minutes starts a new visit, and the previous jr_seen becomes jr_last_visit, the
// baseline the Jobs page compares against. Reloads and clicks within a visit don't move it.
const VISIT_GAP_MS = 10 * 60 * 1000;
const YEAR = 60 * 60 * 24 * 365;

function markVisit(req: NextRequest, res: NextResponse): NextResponse {
  const now = Date.now();
  const seen = Number(req.cookies.get("jr_seen")?.value);
  const opts = { maxAge: YEAR, path: "/", sameSite: "lax" as const };
  if (seen && now - seen > VISIT_GAP_MS) res.cookies.set("jr_last_visit", String(seen), opts);
  res.cookies.set("jr_seen", String(now), opts);
  return res;
}

// Optional password (JOBRADAR_PASSWORD). When set, the browser asks for it once (HTTP Basic
// auth, any user name; UTF-8) and the server passes it on to the API in a header.
function sameText(a: string, b: string): boolean {
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

export function passwordOk(header: string | null, password: string): boolean {
  if (!password) return true;
  const [scheme, token] = (header ?? "").split(" ");
  if (scheme?.toLowerCase() !== "basic" || !token) return false;
  let decoded: string;
  try {
    decoded = new TextDecoder().decode(Uint8Array.from(atob(token), (c) => c.charCodeAt(0)));
  } catch {
    return false;
  }
  const i = decoded.indexOf(":");
  return i >= 0 && sameText(decoded.slice(i + 1), password);
}

export async function middleware(req: NextRequest) {
  const password = process.env.JOBRADAR_PASSWORD ?? "";
  if (!passwordOk(req.headers.get("authorization"), password)) {
    return new NextResponse("JobRadar password required", {
      status: 401,
      headers: { "WWW-Authenticate": 'Basic realm="JobRadar", charset="UTF-8"' },
    });
  }
  const { pathname } = req.nextUrl;
  if (OPEN.some((rx) => rx.test(pathname))) return NextResponse.next();
  if (req.cookies.get("jr_resume")?.value === "1") return markVisit(req, NextResponse.next());
  let hasResume = false;
  try {
    const headers: Record<string, string> = password ? { "x-jobradar-key": encodeURIComponent(password) } : {};
    const res = await fetch(`${API_URL}/onboarding`, { cache: "no-store", headers });
    hasResume = res.ok && (await res.json()).has_resume === true;
  } catch {
    return NextResponse.next(); // API down: let the page show its own error
  }
  if (!hasResume) {
    const url = req.nextUrl.clone();
    url.pathname = "/welcome";
    url.search = "";
    return NextResponse.redirect(url);
  }
  const res = markVisit(req, NextResponse.next());
  res.cookies.set("jr_resume", "1", { maxAge: 60 * 60 * 12, path: "/", sameSite: "lax" });
  return res;
}

export const config = { matcher: ["/((?!api|_next/static|_next/image).*)"] };
