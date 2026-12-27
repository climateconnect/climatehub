import React from "react";
import { getLocalePrefix } from "../../public/lib/apiOperations";
import { getAllHubs } from "../../public/lib/hubOperations";
import { getSitemapEntries, getSitemapOrigin, sitemapLocales } from "../../public/lib/sitemap";
import type { SitemapEntry } from "../../public/lib/sitemap";
import { getAllBlogPosts } from "../../public/lib/webflowOperations";

// The standalone Next.js build does not include the pages source directory.
const STATIC_PAGE_PROPS = {
  "/": {
    priority: 1,
    changefreq: "hourly",
  },
  "/about": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/browse": {
    priority: 1,
    changefreq: "hourly",
  },
  "/organizations": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/members": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/donate": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/events": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/faq": {
    priority: 0.9,
    changefreq: "daily",
  },
  "/jobs": {
    priority: 0.9,
    changefreq: "weekly",
  },
  "/imprint": {
    priority: 0.5,
    changefreq: "monthly",
  },
  "/privacy": {
    priority: 0.5,
    changefreq: "weekly",
  },
  "/terms": {
    priority: 0.5,
    changefreq: "weekly",
  },
  "/blog": { priority: 0.7, changefreq: "weekly" },
  "/climatehubs": { priority: 0.7, changefreq: "weekly" },
  "/donorforest": { priority: 0.7, changefreq: "weekly" },
  "/press": { priority: 0.7, changefreq: "weekly" },
  "/team": { priority: 0.7, changefreq: "weekly" },
  "/transparency": { priority: 0.7, changefreq: "weekly" },
  "/verein": { priority: 0.7, changefreq: "weekly" },
};

const renderEntry = (url: string, priority: number, changefreq: string, lastmod?: string) => {
  return `<url>
      <loc>${url}</loc>
      ${lastmod ? `<lastmod>${lastmod}</lastmod>` : ``}
      <changefreq>${changefreq}</changefreq>
      <priority>${priority}</priority>
    </url>`;
};

export async function getServerSideProps(ctx) {
  const locale = sitemapLocales.find((lang) => ctx.query.language_code_dot_xml === `${lang}.xml`);
  if (!locale) return { notFound: true };

  const [projects, organizations, members, hubs, posts] = await Promise.all([
    getSitemapEntries("projects", locale),
    getSitemapEntries("organizations", locale),
    getSitemapEntries("members", locale),
    getAllHubs(locale),
    getAllBlogPosts(locale),
  ]);
  const origin = getSitemapOrigin();
  const prefix = getLocalePrefix(locale);
  const base = origin + prefix;
  const staticPages = Object.entries(STATIC_PAGE_PROPS).map(([path, { priority, changefreq }]) => {
    const url = path === "/" && prefix ? base : base + path;
    return renderEntry(url, priority, changefreq);
  });

  const renderPages = (path: string, entries: SitemapEntry[], priority: number) =>
    entries.map((entry) =>
      renderEntry(
        `${path}/${encodeURIComponent(entry.url_slug)}`,
        priority,
        "daily",
        entry.updated_at
      )
    );

  // The public hub list contains launched top-level hubs only.
  const hubPages = hubs.flatMap((hub: SitemapEntry) => {
    const url = `${base}/hubs/${encodeURIComponent(hub.url_slug)}`;
    return [
      renderEntry(url, 1, "daily", hub.updated_at),
      ...["browse", "organizations", "members", "events"].map((section) =>
        renderEntry(`${url}/${section}`, 0.9, "daily", hub.updated_at)
      ),
    ];
  });

  const entries = [
    ...staticPages,
    ...renderPages(`${base}/projects`, projects, 1),
    ...renderPages(`${base}/organizations`, organizations, 0.9),
    ...renderPages(`${base}/profiles`, members, 0.8),
    ...hubPages,
    ...renderPages(`${origin}/post`, posts, 0.9),
  ];
  ctx.res.setHeader("Content-Type", "text/xml");
  ctx.res.write(`<?xml version="1.0" encoding="UTF-8"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    ${entries.join("\n    ")}
    </urlset>`);
  ctx.res.end();
  return { props: {} };
}

const Sitemap = () => <></>;

export default Sitemap;
