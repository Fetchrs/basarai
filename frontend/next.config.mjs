const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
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
        {
          source: '/mcp',
          destination: 'http://127.0.0.1:8000/mcp',
        },
        {
          source: '/.well-known/oauth-protected-resource/:path*',
          destination: 'http://127.0.0.1:8000/.well-known/oauth-protected-resource/:path*',
        },
      ],
      fallback: [
        {
          // Build-time destination. Standalone does not re-read next.config at
          // start, so this must match the container default BACKEND_PORT (8000).
          source: '/api/:path*',
          destination: 'http://127.0.0.1:8000/:path*',
        },
      ],
    };
  },
};

export default nextConfig;
