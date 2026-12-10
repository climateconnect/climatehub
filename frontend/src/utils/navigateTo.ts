/**
 * Loads `url` as a full page, like following a plain link.
 * A separate module so tests can mock it (jsdom can't navigate).
 */
export const navigateTo = (url: string): void => {
  window.location.assign(url);
};
