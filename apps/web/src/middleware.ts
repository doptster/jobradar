import { NextResponse, type NextRequest } from "next/server";

// JobRadar needs your resume before anything else: titles, fit and gaps all come from it.
// Until one is uploaded, every page redirects to the setup wizard.
const API_URL = process.env.JOBRADAR_API_URL ?? "http://localhost:8000";
const OPEN = [/^\/welcome/, /^\/print\//, /^\/_next\//, /^\/favicon/, /\.(svg|png|ico|txt)$/];

export async function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (OPEN.some((rx) => rx.test(pathname)) || req.cookies.get("jr_resume")?.value === "1") {
    return NextResponse.next();
  }
  let hasResume = false;
  try {
    const res = await fetch(`${API_URL}/onboarding`, { cache: "no-store" });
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
  const res = NextResponse.next();
  res.cookies.set("jr_resume", "1", { maxAge: 60 * 60 * 12, path: "/", sameSite: "lax" });
  return res;
}

export const config = { matcher: ["/((?!api|_next/static|_next/image).*)"] };
