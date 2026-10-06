import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  distDir: ".next",
  images: { unoptimized: true },
  trailingSlash: true,
  allowedDevOrigins: ["http://127.0.0.1:3001", "http://localhost:3001"],
};

export default nextConfig;
