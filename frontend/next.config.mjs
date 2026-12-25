const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;

// Build-time destination. Standalone does not re-read next.config at start, so
// this must match the container default BACKEND_PORT (8000). The e2e tests run
// their own backend, so they never reach one that uses real data.
const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN || 'http://127.0.0.1:8000';
const remotePatterns = [];

if (supabaseUrl) {
  const { protocol, hostname, port } = new URL(supabaseUrl);

  remotePatterns.push({
    protocol: protocol.replace(':', ''),
    hostname,
    port,
    pathname: '/storage/v1/object/public/**',
  });
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
  // The e2e tests build apart, so they can run beside `npm run dev`.
  distDir: process.env.NEXT_DIST_DIR || '.next',
  images: {
    remotePatterns,
  },
  experimental: {
    // Rewrites to the backend time out after 30s by default. MCP calls such as
    // get_generation wait up to about 45s, so allow well past that.
    proxyTimeout: 120_000,
  },
  async rewrites() {
    return {
      beforeFiles: [],
      // The MCP server and its OAuth metadata live outside /api (ADR 0001).
      // afterFiles, not fallback: /mcp would otherwise match the [brandId] page.
      afterFiles: [
        { source: '/mcp', destination: `${BACKEND_ORIGIN}/mcp` },
        // :path* also matches the bare /.well-known/oauth-protected-resource.
        {
          source: '/.well-known/oauth-protected-resource/:path*',
          destination: `${BACKEND_ORIGIN}/.well-known/oauth-protected-resource/:path*`,
        },
        {
          source: '/.well-known/oauth-authorization-server',
          destination: `${BACKEND_ORIGIN}/.well-known/oauth-authorization-server`,
        },
      ],
      fallback: [{ source: '/api/:path*', destination: `${BACKEND_ORIGIN}/:path*` }],
    };
  },
};

export default nextConfig;
