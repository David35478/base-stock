/** @type {import('next').NextConfig} */
const nextConfig = {
  outputFileTracingRoot: process.cwd(),
  allowedDevOrigins: ["*.vercel.run", "*.ml.ai"],
  images: { remotePatterns: [{ protocol: "https", hostname: "metadata.coinbase.com" }] },
};

export default nextConfig;
