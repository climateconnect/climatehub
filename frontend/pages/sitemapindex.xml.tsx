import React from "react";
import { getSitemapOrigin, sitemapLocales } from "../public/lib/sitemap";

export async function getServerSideProps(ctx) {
  const res = ctx.res;
  const baseUrl = getSitemapOrigin();
  res.setHeader("Content-Type", "text/xml");
  res.write(`<?xml version="1.0" encoding="UTF-8"?>
  <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    ${sitemapLocales
      .map((locale) => `<sitemap><loc>${baseUrl}/sitemap/${locale}.xml</loc></sitemap>`)
      .join("\n    ")}
  </sitemapindex>`);
  res.end();

  return { props: {} };
}

const SitemapIndex = () => <></>;

export default SitemapIndex;
