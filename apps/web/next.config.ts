import type { NextConfig } from "next";

// Forms (server actions) carry uploads such as your resume PDF: Next.js caps them at 1 MB
// by default, too small for many resumes.
// Extra hosts allowed to submit forms (server actions), comma-separated. Set only when
// JobRadar is opened through a forwarding address, e.g. a GitHub codespace
// (<name>-3000.app.github.dev); the .devcontainer setup sets it to that exact address.
const allowedOrigins = (process.env.JOBRADAR_ALLOWED_ORIGINS ?? "").split(",").map((s) => s.trim()).filter(Boolean);

const nextConfig: NextConfig = {
  output: "standalone",
  experimental: { serverActions: { bodySizeLimit: "10mb", ...(allowedOrigins.length ? { allowedOrigins } : {}) } },
};

export default nextConfig;
