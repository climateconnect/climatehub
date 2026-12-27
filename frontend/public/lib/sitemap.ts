import type { CcLocale } from "../../src/types";
import { apiRequest } from "./apiOperations";

export const sitemapLocales = ["en", "de"] as const;
export const getSitemapOrigin = () =>
  (process.env.BASE_URL || "https://climatehub.org").replace(/\/$/, "");

export type SitemapEntry = {
  url_slug: string;
  updated_at?: string;
};

type SitemapPage = {
  next: string | null;
  results: SitemapEntry[];
};

export async function getSitemapEntries(
  type: "projects" | "organizations" | "members",
  locale: CcLocale
): Promise<SitemapEntry[]> {
  const path = `/api/sitemap/${type}/`;
  const entries: SitemapEntry[] = [];
  const seen = new Set<string>();
  let query = "?page_size=1000";
  while (!seen.has(query)) {
    seen.add(query);
    const { data } = await apiRequest<SitemapPage>({ method: "get", url: path + query, locale });
    entries.push(...data.results);
    if (!data.next) return entries;
    // DRF may cap the page size. Reuse its query, keeping apiRequest on the configured API.
    query = new URL(data.next, getSitemapOrigin()).search;
  }
  throw new Error(`Repeated page in ${type} sitemap`);
}
