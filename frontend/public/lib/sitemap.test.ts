import { getServerSideProps as sitemap } from "../../pages/sitemap/[language_code_dot_xml]";
import { getServerSideProps as sitemapIndex } from "../../pages/sitemapindex.xml";
import { apiRequest } from "./apiOperations";
import { getAllHubs } from "./hubOperations";
import { getAllBlogPosts } from "./webflowOperations";

jest.mock("./apiOperations", () => ({
  ...jest.requireActual("./apiOperations"),
  apiRequest: jest.fn(),
}));
jest.mock("./hubOperations", () => ({ getAllHubs: jest.fn() }));
jest.mock("./webflowOperations", () => ({ getAllBlogPosts: jest.fn() }));

const origin = "https://climatehub.org";
const originalBaseUrl = process.env.BASE_URL;
const request = apiRequest as jest.Mock;

beforeEach(() => {
  delete process.env.BASE_URL;
  (getAllHubs as jest.Mock).mockResolvedValue([{ url_slug: "north" }]);
  (getAllBlogPosts as jest.Mock).mockResolvedValue([]);
  request.mockImplementation(async ({ url }) => {
    const { pathname, searchParams } = new URL(url, origin);
    const page = searchParams.get("page") || "1";
    return {
      data: {
        results: [{ url_slug: `item ${page}`, updated_at: "2026-12-01" }],
        next: page === "1" ? `https://api.example.org${pathname}?page=2&page_size=1000` : null,
      },
    };
  });
});

afterEach(() => {
  jest.resetAllMocks();
  if (originalBaseUrl === undefined) delete process.env.BASE_URL;
  else process.env.BASE_URL = originalBaseUrl;
});

async function render(language?: string) {
  const res = { setHeader: jest.fn(), write: jest.fn(), end: jest.fn() };
  if (language) {
    await sitemap({ query: { language_code_dot_xml: `${language}.xml` }, locale: "en", res });
  } else {
    await sitemapIndex({ res });
  }
  const doc = new DOMParser().parseFromString(res.write.mock.calls[0][0], "application/xml");
  expect(doc.querySelector("parsererror")).toBeNull();
  return doc;
}

it("lists each language in its own sitemap element on the configured host", async () => {
  process.env.BASE_URL = "https://example.org";
  const doc = await render();
  const entries = Array.from(doc.getElementsByTagName("sitemap"));
  expect(entries.map((entry) => entry.getElementsByTagName("loc").length)).toEqual([1, 1]);
  expect(entries.map((entry) => entry.textContent?.trim())).toEqual([
    "https://example.org/sitemap/en.xml",
    "https://example.org/sitemap/de.xml",
  ]);
});

it.each([
  ["en", ""],
  ["de", "/de"],
])("lists public pages and all API pages for %s", async (language, prefix) => {
  const doc = await render(language);
  const urls = Array.from(doc.getElementsByTagName("loc"), (loc) => loc.textContent);
  const base = origin + prefix;
  expect(urls).toContain(prefix ? base : base + "/");
  expect(urls).toContain(base + "/about");
  expect(urls).toContain(base + "/hubs/north/events");
  const datedEntry = doc.getElementsByTagName("lastmod")[0].parentElement!;
  expect(Array.from(datedEntry.children, (child) => child.tagName)).toEqual([
    "loc",
    "lastmod",
    "changefreq",
    "priority",
  ]);
  for (const path of ["projects", "organizations", "profiles"]) {
    expect(urls).toContain(`${base}/${path}/item%201`);
    expect(urls).toContain(`${base}/${path}/item%202`);
  }
  expect(urls).not.toContain(base + "/settings");
  expect(urls).not.toContain(base + "/_error");
  expect(urls.some((url) => url?.includes("?hub="))).toBe(false);
  expect(new Set(urls).size).toBe(urls.length);
  expect(request).toHaveBeenCalledTimes(6);
  expect(request.mock.calls.every(([args]) => args.url.startsWith("/api/sitemap/"))).toBe(true);
  expect(getAllBlogPosts).toHaveBeenCalledWith(language);
});

it("rejects unsupported sitemap paths before fetching entries", async () => {
  await expect(sitemap({ query: { language_code_dot_xml: "foo.xml" } })).resolves.toEqual({
    notFound: true,
  });
  expect(request).not.toHaveBeenCalled();
});

it("keeps static pages when the API lists are empty", async () => {
  request.mockResolvedValue({ data: { results: [], next: null } });
  const doc = await render("en");
  expect(doc.getElementsByTagName("loc")[0].textContent).toBe(origin + "/");
  expect(request).toHaveBeenCalledTimes(3);
});

it("stops on a repeated page instead of writing a partial sitemap", async () => {
  request.mockResolvedValue({ data: { results: [], next: "?page=2" } });
  await expect(render("en")).rejects.toThrow("Repeated page");
  expect(request).toHaveBeenCalledTimes(6);
});
