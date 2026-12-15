// Kept free of other imports, because the middleware (edge runtime) uses it.

/**
 * Sub-hub slugs are composed as `<parent slug>_<sub-hub segment>` (see
 * `extractHubUrlsFromContext`), e.g. "perth_energy". Returns the parent slug
 * for a sub-hub slug and the slug itself otherwise.
 */
export function getParentHubSlug(hubSlug: string): string {
  return hubSlug.split("_")[0];
}
