const pick = require("lodash/pick");

const withBundleAnalyzer = require("@next/bundle-analyzer")({
  enabled: process.env.ANALYZE === "true",
});

require("dotenv").config();

const {
  isWasseraktionswochenEnabled,
  WASSERAKTIONSWOCHEN_PATH,
  WASSERAKTIONSWOCHEN_PARENT_SLUG,
} = require("./public/data/wasseraktionswochen_config");

const LOCATION_HUBS = (process.env.LOCATION_HUBS || "").split(",").filter(Boolean);

// Hosts that permanently redirect to https://climatehub.org (regex, anchored by Next.js)
const CANONICAL_REDIRECT_HOSTS = "(?:(?:www\\.)?climateconnect\\.earth|www\\.climatehub\\.org)";

module.exports = withBundleAnalyzer({
  generateBuildId: async () => process.env.BUILD_SHA || "dev",
  // Emit .next/standalone with only the traced runtime files. The App Service
  // deploy ships that instead of the full node_modules (~150k files), which
  // made Kudu's rsync step run into its timeout.
  output: "standalone",
  outputFileTracingRoot: __dirname,
  // The tracer ignores the "module-sync" export condition, but Node 22 resolves
  // it, so these packages' require.mjs entry points must be added explicitly.
  outputFileTracingIncludes: {
    "/**": [
      "./node_modules/async-function/*.mjs",
      "./node_modules/async-generator-function/*.mjs",
      "./node_modules/generator-function/*.mjs",
    ],
  },
  // Workaround for Next 15 pages-router dev HMR crash when receiving malformed
  // `isrManifest` payloads (data can be `{}` before router is ready).
  devIndicators: false,
  // Disable ESLint during build - it's already run separately in CI
  eslint: {
    ignoreDuringBuilds: true,
  },
  // Read set variables from `.env` file
  //For CUSTOM_HUB_URLS use a string of urls split by commas, e.g. CUSTOM_HUB_URLS=url1,url2,url3
  env: pick(process.env, [
    "API_HOST",
    "API_URL",
    "BASE_URL",
    "BASE_URL_HOST",
    "BUILD_SHA",
    "BUILD_TIMESTAMP",
    "CUSTOM_HUB_URLS",
    "DONATION_CAMPAIGN_RUNNING",
    "ENVIRONMENT",
    "GOOGLE_ANALYTICS_CODE",
    "LATEST_NEWSLETTER_LINK",
    "LOCATION_HUBS",
    "LETS_ENCRYPT_FILE_CONTENT",
    "SOCKET_URL",
    "WASSERAKTIONSWOCHEN_FEATURE",
    "WEBFLOW_API_TOKEN",
    "WEBFLOW_SITE_ID",
    "FRONTEND_SENTRY_DSN",
  ]),
  i18n: {
    locales: ["en", "de"],
    defaultLocale: "en",
  },
  exportPathMap: async function (defaultPathMap) {
    return defaultPathMap;
  },
  async redirects() {
    const existingRedirects = [
      {
        source: "/",
        destination: "/browse",
        has: [
          {
            type: "cookie",
            key: "auth_token",
          },
        ],
        permanent: false,
      },
      {
        source: "/spenden",
        destination: "/de/donate?utm_source=shortlink&utm_medium=redirect&utm_content=spenden",
        permanent: true,
      },
      {
        source: "/spendenwald",
        destination: "/de/donate?utm_source=shortlink&utm_medium=redirect&utm_content=spendenwald",
        // disabled redirect to donorforest for now
        // as the donorforest is not up to date
        // destination: "/de/donorforest",
        permanent: true,
      },
      {
        source: "/klimakuechen-erlangen",
        destination:
          "/de/projects/klimakuechen?hub=erlangen&utm_source=shortlink&utm_medium=redirect&utm_campaign=erlangen&utm_content=klimakuechen-erlangen",
        permanent: true,
      },
      {
        source: "/blog/weihnachten",
        destination:
          "/post/es-ist-weihnachtszeit-auf-climate-connect?utm_source=shortlink&utm_medium=redirect&utm_content=blog-weihnachten",
        permanent: true,
      },
      {
        source: "/klimapuzzle",
        destination:
          "/de/projects/workshop-klimapuzzle?hub=marburg&utm_source=shortlink&utm_medium=redirect&utm_campaign=marburg&utm_content=klimapuzzle",
        permanent: true,
      },
      {
        source: "/balkonien-em",
        destination:
          "/de/projects/balkonien-26-in-kenzingen?hub=em&utm_source=shortlink&utm_medium=redirect&utm_campaign=em&utm_content=balkonien",
        permanent: true,
      },
      {
        source: "/balkonien-ks",
        destination:
          "/de/projects/balkonien-26-in-kassel?hub=kassel&utm_source=shortlink&utm_medium=redirect&utm_campaign=kassel&utm_content=balkonien",
        permanent: true,
      },
      {
        source: "/balkonien-mr",
        destination:
          "/de/projects/alles-muss-raus-ubrige-pv-module-von-balkonien-26-zu-verschenken?hub=marburg&utm_source=shortlink&utm_medium=redirect&utm_campaign=marburg&utm_content=balkonien",
        permanent: true,
      },
      {
        source: "/mikrowald-erlangen",
        destination:
          "/de/organizations/mikrowald-erlangen?hub=erlangen&utm_source=shortlink&utm_medium=redirect&utm_campaign=erlangen&utm_content=mikrowald-erlangen",
        permanent: true,
      },
      {
        source: "/hitzefrei",
        destination:
          "/de/projects/wurzburg-entsiegeln?hub=wuerzburg&utm_source=shortlink&utm_medium=redirect&utm_campaign=wuerzburg&utm_content=hitzefrei",
        permanent: true,
      },
      {
        source: "/upcycling",
        destination:
          "https://climatehub.org/de/projects/aktionstag-upcycling?hub=kassel&utm_source=shortlink&utm_medium=redirect&utm_campaign=kassel&utm_content=upcycling",
        permanent: true,
      },
      {
        source: "/gradjetzt",
        destination:
          "https://climatehub.org/de/projects/gradjetzt-gegen-die-angst-marburg?hub=marburg&utm_source=shortlink&utm_medium=redirect&utm_campaign=marburg&utm_content=gradjetzt",
        permanent: true,
      },
      {
        source: "/ewt",
        destination:
          "https://climatehub.org/de/projects/energiewendetag-marburg?hub=marburg&utm_source=shortlink&utm_campaign=marburg&utm_medium=redirect&utm_content=ewt",
        permanent: true,
      },
      {
        source: "/zukunftlive",
        destination:
          "https://climatehub.org/de/projects/mit-doktor-whatson-und-dem-climatehub-potsdam?hub=potsdam&utm_source=shortlink&utm_medium=redirect&utm_campaign=potsdam&utm_content=zukunftlive",
        permanent: true,
      },
      {
        source: "/naechsterhalt",
        destination:
          "https://climatehub.org/de/projects/nachster-halt-zukunft?hub=erlangen&utm_source=shortlink&utm_campaign=erlangen&utm_medium=redirect&utm_content=naechsterhalt",
        permanent: true,
      },
      {
        source: "/waerme",
        destination:
          "https://climatehub.org/de/projects/warmepumpen-in-mehrfamilienhausern-besichtigen?hub=em&utm_source=shortlink&utm_medium=redirect&utm_campaign=em&utm_content=waerme",
        permanent: true,
      },
      {
        source: "/show-em",
        destination:
          "https://climatehub.org/de/projects/cycling-cities-liveshow-in-emmendingen?hub=em&utm_source=shortlink&utm_medium=redirect&utm_campaign=em&utm_content=show-em",
        permanent: true,
      },
      {
        source: "/hubs/prio1",
        destination: "/hubs/prio1/browse",
        permanent: false,
      },
      {
        source: "/join",
        destination: "/jobs?utm_source=shortlink&utm_medium=redirect&utm_content=join",
        permanent: true,
      },
    ];

    // Conditionally add Wasseraktionswochen redirect
    if (isWasseraktionswochenEnabled()) {
      existingRedirects.push({
        source: `/projects/${WASSERAKTIONSWOCHEN_PARENT_SLUG}`,
        destination: WASSERAKTIONSWOCHEN_PATH,
        permanent: false,
      });
    }

    const domainRedirects = [
      // 1. Potsdam project shortcuts on potsdam.climateconnect.earth
      {
        source: "/balkonsolar",
        has: [{ type: "host", value: "potsdam.climateconnect.earth" }],
        destination: `https://climatehub.org/de/projects/potsdam-balkon-solar?hub=potsdam&utm_source=subdomain&utm_medium=redirect&utm_campaign=potsdam&utm_content=balkonsolar`,
        permanent: true,
      },
      {
        source: "/stadtacker",
        has: [{ type: "host", value: "potsdam.climateconnect.earth" }],
        destination: `https://climatehub.org/de/projects/stadtacker-eine-bildungsgartnerei-der-zukunft-fur-potsdam?hub=potsdam&utm_source=subdomain&utm_medium=redirect&utm_campaign=potsdam&utm_content=stadtacker`,
        permanent: true,
      },
      {
        source: "/fassadenbegrünung",
        has: [{ type: "host", value: "potsdam.climateconnect.earth" }],
        destination: `https://climatehub.org/de/projects/stadtgrun-fassadenbegrunung?hub=potsdam&utm_source=subdomain&utm_medium=redirect&utm_campaign=potsdam&utm_content=fassadenbegruenung`,
        permanent: true,
      },
      // Kassel project shortcuts on kassel.climatehub.org
      {
        source: "/hitzefrei",
        has: [{ type: "host", value: "kassel.climatehub.org" }],
        destination: `https://climatehub.org/de/projects/kassel-hitzefrei-kickoff?hub=kassel&utm_source=subdomain&utm_medium=redirect&utm_campaign=kassel&utm_content=hitzefrei`,
        permanent: true,
      },
      {
        source: "/100",
        has: [{ type: "host", value: "marburg.climatehub.org" }],
        destination: `https://climatehub.org/de/hubs/marburg/crowdfunding?utm_source=subdomain&utm_medium=redirect&utm_campaign=marburg&utm_content=crowdfunding`,
        permanent: false,
      },
      {
        source: "/100",
        has: [{ type: "host", value: "potsdam.climatehub.org" }],
        destination: `https://climatehub.org/de/hubs/potsdam/crowdfunding?utm_source=subdomain&utm_medium=redirect&utm_campaign=potsdam&utm_content=crowdfunding`,
        permanent: false,
      },
      {
        source: "/100",
        has: [{ type: "host", value: "em.climatehub.org" }],
        destination: `https://climatehub.org/de/hubs/em/crowdfunding?utm_source=subdomain&utm_medium=redirect&utm_campaign=em&utm_content=crowdfunding`,
        permanent: false,
      },
      // 2. Cross-domain subdomain redirects (German first, then English fallback)
      // Must be permanent: false (302) — 301s are cached by browsers, breaking language switching.
      ...LOCATION_HUBS.map((hubSlug) => ({
        source: "/:path*",
        has: [
          { type: "host", value: `${hubSlug}.climateconnect.earth` },
          { type: "header", key: "Accept-Language", value: "de.*" },
        ],
        destination: `https://climatehub.org/de/hubs/${hubSlug}?utm_source=subdomain&utm_medium=redirect&utm_campaign=${hubSlug}`,
        permanent: false,
      })),
      ...LOCATION_HUBS.map((hubSlug) => ({
        source: "/:path*",
        has: [{ type: "host", value: `${hubSlug}.climateconnect.earth` }],
        destination: `https://climatehub.org/hubs/${hubSlug}?utm_source=subdomain&utm_medium=redirect&utm_campaign=${hubSlug}`,
        permanent: false,
      })),
      // 3. New-domain subdomain redirects (potsdam.climatehub.org → climatehub.org/hubs/potsdam)
      // Must be permanent: false (302) — 301s are cached by browsers, breaking language switching.
      ...LOCATION_HUBS.map((hubSlug) => ({
        source: "/:path*",
        has: [
          { type: "host", value: `${hubSlug}.climatehub.org` },
          { type: "header", key: "Accept-Language", value: "de.*" },
        ],
        destination: `https://climatehub.org/de/hubs/${hubSlug}?utm_source=subdomain&utm_medium=redirect&utm_campaign=${hubSlug}`,
        permanent: false,
      })),
      ...LOCATION_HUBS.map((hubSlug) => ({
        source: "/:path*",
        has: [{ type: "host", value: `${hubSlug}.climatehub.org` }],
        destination: `https://climatehub.org/hubs/${hubSlug}?utm_source=subdomain&utm_medium=redirect&utm_campaign=${hubSlug}`,
        permanent: false,
      })),
      // 4. Subdomain aliases (e.g. wue → wuerzburg)
      // Must be permanent: false (302) — 301s are cached by browsers, breaking language switching.
      {
        source: "/:path*",
        has: [
          { type: "host", value: "wue.climateconnect.earth" },
          { type: "header", key: "Accept-Language", value: "de.*" },
        ],
        destination: `https://climatehub.org/de/hubs/wuerzburg?utm_source=subdomain&utm_medium=redirect&utm_campaign=wue`,
        permanent: false,
      },
      {
        source: "/:path*",
        has: [{ type: "host", value: "wue.climateconnect.earth" }],
        destination: `https://climatehub.org/hubs/wuerzburg?utm_source=subdomain&utm_medium=redirect&utm_campaign=wue`,
        permanent: false,
      },
      {
        source: "/:path*",
        has: [
          { type: "host", value: "wue.climatehub.org" },
          { type: "header", key: "Accept-Language", value: "de.*" },
        ],
        destination: `https://climatehub.org/de/hubs/wuerzburg?utm_source=subdomain&utm_medium=redirect&utm_campaign=wue`,
        permanent: false,
      },
      {
        source: "/:path*",
        has: [{ type: "host", value: "wue.climatehub.org" }],
        destination: `https://climatehub.org/hubs/wuerzburg?utm_source=subdomain&utm_medium=redirect&utm_campaign=wue`,
        permanent: false,
      },
      // 5. Main domain catch-all (locale: false to preserve /de prefix in external redirect)
      // Covers the old domain and all www aliases. Next.js anchors host values as ^value$,
      // so www hosts must be listed explicitly.
      {
        source: "/de/:path*",
        has: [{ type: "host", value: CANONICAL_REDIRECT_HOSTS }],
        destination: `https://climatehub.org/de/:path*`,
        permanent: true,
        locale: false,
      },
      {
        source: "/:path*",
        has: [{ type: "host", value: CANONICAL_REDIRECT_HOSTS }],
        destination: `https://climatehub.org/:path*`,
        permanent: true,
      },
    ];

    return [...domainRedirects, ...existingRedirects];
  },
  async rewrites() {
    const djangoBackend = process.env.API_URL || "";
    return [
      {
        source: "/events/feed.ics",
        destination: `${djangoBackend}/api/events/feed.ics/`,
      },
      {
        source: "/hubs/:hubUrl/events/feed.ics",
        destination: `${djangoBackend}/api/events/feed.ics/`,
      },
      {
        source: "/hubs/:hubUrl/:subHub/events/feed.ics",
        destination: `${djangoBackend}/api/events/feed.ics/`,
      },
    ];
  },
  webpack(config) {
    config.module.rules.push({
      test: /\.svg$/,
      use: ["@svgr/webpack"],
    });
    return config;
  },
});

// Injected content via Sentry wizard below

const { withSentryConfig } = require("@sentry/nextjs");

module.exports = withSentryConfig(module.exports, {
  // For all available options, see:
  // https://www.npmjs.com/package/@sentry/webpack-plugin#options

  org: "climate-connect-ggmbh",
  project: "climatehub-frontend",

  // Only print logs for uploading source maps in CI
  silent: !process.env.CI,

  // For all available options, see:
  // https://docs.sentry.io/platforms/javascript/guides/nextjs/manual-setup/

  // Upload a larger set of source maps for prettier stack traces (increases build time)
  widenClientFileUpload: true,

  // Uncomment to route browser requests to Sentry through a Next.js rewrite to circumvent ad-blockers.
  // This can increase your server load as well as your hosting bill.
  // Note: Check that the configured route will not match with your Next.js middleware, otherwise reporting of client-
  // side errors will fail.
  // tunnelRoute: "/monitoring",

  webpack: {
    // Enables automatic instrumentation of Vercel Cron Monitors. (Does not yet work with App Router route handlers.)
    // See the following for more information:
    // https://docs.sentry.io/product/crons/
    // https://vercel.com/docs/cron-jobs
    automaticVercelMonitors: true,

    // Tree-shaking options for reducing bundle size
    treeshake: {
      // Automatically tree-shake Sentry logger statements to reduce bundle size
      removeDebugLogging: true,
    },
  },
});
