/**
 * Configuration for Wasseraktionswochen special event page
 * Note: plain JS (CommonJS) module
 */

const WASSERAKTIONSWOCHEN_PARENT_SLUG = "wasseraktionswochen-143-2932026";
const WASSERAKTIONSWOCHEN_PATH = "/hubs/em/wasseraktionswochen";

/**
 * Check if Wasseraktionswochen feature is enabled (server-side only)
 * Use this in getServerSideProps
 */
const isWasseraktionswochenEnabled = () => {
  return process.env.WASSERAKTIONSWOCHEN_FEATURE === "true";
};

const isWasseraktionswochenSubEvent = (project) => {
  return project?.parent_project_slug === WASSERAKTIONSWOCHEN_PARENT_SLUG;
};

const getWasseraktionswochenUrl = (locale) => {
  const prefix = locale === "de" ? "/de" : "";
  return prefix + WASSERAKTIONSWOCHEN_PATH;
};

module.exports = {
  WASSERAKTIONSWOCHEN_PARENT_SLUG,
  WASSERAKTIONSWOCHEN_PATH,
  isWasseraktionswochenEnabled,
  getWasseraktionswochenUrl,
  isWasseraktionswochenSubEvent,
};
