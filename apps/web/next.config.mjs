/** @type {import('next').NextConfig} */
const API = process.env.AH_API_URL || "http://127.0.0.1:8000";
const nextConfig = {
  reactStrictMode: false,
  compress: false, // compression buffers the chat event stream
  devIndicators: false,
  // The browser only talks to Next.js; /api/* goes to the FastAPI backend.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/:path*` }];
  },
  experimental: { proxyTimeout: 1800000 }, // agent runs can take many minutes
};
export default nextConfig;
