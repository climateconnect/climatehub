# Requirements brief: native Next.js blog pages instead of embedded Webflow pages

**Status**: Idea, parked for later. No decisions beyond the direction below. Open questions in section 7. No GitHub issue created yet.
**Date**: 2026-12-15
**Stakeholder**: Harald Walker (product owner, maintainer)
**Input**: conversation with Harald on 2026-12-15; code as of `master` 4232f1d27.
**Related**: `frontend/pages/blog.tsx`, `frontend/pages/post/[postUrl].tsx`, `frontend/src/utils/webflow.ts` (`retrievePage`), `frontend/src/components/webflow/WebflowPage.tsx`, `frontend/public/lib/webflowOperations.ts` (`getAllBlogPosts`), `frontend/pages/sitemap/[language_code_dot_xml].tsx`, `doc/requirements/devlink-in-git.md`

---

## 1. Problem

The blog overview (`/blog`) and single posts (`/post/<slug>`) are Webflow pages. `retrievePage` fetches the published HTML from `climateconnect.webflow.io` and `WebflowPage` renders it inside our layout. We want to get rid of embedded Webflow pages over time, and the blog is one of them.

## 2. Goal

Render the blog overview and single posts as regular Next.js pages that use our own components. The editors keep writing posts in the Webflow CMS, which then serves only as the content source and is read through the Webflow Data API (v2).

Out of scope: moving blog content out of Webflow or replacing the CMS.

## 3. What exists today

- **Embedded pages**: `pages/blog.tsx` and `pages/post/[postUrl].tsx` embed the Webflow HTML. The post list on `/blog` is Webflow's own collection list.
- **API usage**: only `getAllBlogPosts` (`public/lib/webflowOperations.ts`) uses the API. It calls `GET https://api.webflow.com/v2/collections/62611a5459ba10520c76f67d/items` with `WEBFLOW_API_TOKEN` and returns `{ url_slug, updated_at }`. Its only caller is the sitemap.
- **Language**: each post has a `language` reference field that points to an item in a Languages collection. The item IDs are hardcoded in `getAllBlogPosts`: `de` → `e8f987c48323e8e2485564e99263ac0e`, `en` → `08ea600611a6f0978326919b604c81c1`. Each post has one language, and translations of the same post are not linked.
- **Sitemap**: `/sitemap/de.xml` lists the German posts and `/sitemap/en.xml` the English ones. Unlike other entries, post URLs get no `/de/` prefix; both languages use `/post/<slug>`.
- **Known gaps in `getAllBlogPosts`**: it doesn't paginate (the API returns at most 100 items per request), and it doesn't exclude draft or archived items.

## 4. Requirements

1. **`/blog`** lists the published posts in the current locale, newest first, built with our MUI components.
2. **`/post/[slug]`** renders a single post: title, date, cover image, body, plus any other fields we decide to show.
3. **Published content only**: use the live items endpoint (`/collections/{id}/items/live`) or filter out drafts and archived items. The sitemap gets the same fix.
4. **Pagination**: fetch all items with `offset`/`limit`, in the list page and in the sitemap.
5. **Caching**: don't call the Webflow API on every request, because of response times and API rate limits. Options are ISR (`getStaticProps` + `revalidate`) or a server-side cache. New posts may appear after a short delay; how long a delay is acceptable is still to be decided.
6. **Rich text body**: the body arrives as an HTML string. Sanitise it and style headings, lists, images, quotes and embeds so posts look good. Images stay on Webflow's CDN.
7. **SEO**: keep the `/post/<slug>` URLs. Provide `<title>`, meta description and Open Graph tags from the CMS fields; Webflow provides these today.
8. **Language mapping in one place**: share the locale ↔ Webflow language ID mapping between the blog pages and the sitemap, or read it from the Languages collection.
9. **Token stays server-side**: only call the API from server-side code (`getServerSideProps`/`getStaticProps`).
10. **Cleanup**: remove the Webflow embedding for these two pages and any DevLink components used only by the blog.

## 5. Effort indication

A small feature rather than a quick swap. Most of the work is styling the rich text body and handling the language rules; the data fetching is simple.

## 6. First step when picking this up

Make one API call with the token and record the real `fieldData` field names (title, body, cover image, author, category, SEO fields, publish date) before designing the pages.

## 7. Open questions

1. **Post in a different language from the URL**: what should happen when a German post is opened at `/post/<slug>` on an English locale? Redirect to `/de/post/<slug>` so the page chrome matches the post, or show it as it is? This affects the sitemap URLs too.
2. **Overview features**: is a plain newest-first list enough, or do we need categories, filters, featured posts or paging?
3. **Freshness**: how quickly must a newly published post appear (minutes with ISR vs on-demand revalidation through a Webflow webhook)?
4. **Design**: does design want to provide a layout for the overview and post pages, or do we follow existing platform pages?
5. **Other content on the blog page**: does the current Webflow `/blog` page contain anything besides the post list (intro text, newsletter sign-up, pre-footer) that we need to rebuild?
