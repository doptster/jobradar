import type { NextConfig } from "next";

// Extra hosts allowed to submit forms (server actions), comma-separated. Set only when
// JobRadar is opened through a forwarding address, e.g. a GitHub codespace
// (<name>-3000.app.github.dev); the .devcontainer setup sets it to that exact address.
const allowedOrigins = (process.env.JOBRADAR_ALLOWED_ORIGINS ?? "").split(",").map((s) => s.trim()).filter(Boolean);

const nextConfig: NextConfig = {
  output: "standalone",
  ...(allowedOrigins.length ? { experimental: { serverActions: { allowedOrigins } } } : {}),
};

export default nextConfig;
