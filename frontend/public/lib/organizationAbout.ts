// Organisation "About" in the rich-text editor (#2435), behind a feature toggle.
// While the toggle is off, the old plain-text field (`about`) is used everywhere.
export const ORGANIZATION_ABOUT_RICH_TEXT_TOGGLE = "ORGANIZATION_ABOUT_RICH_TEXT";

// Text characters without markup; the backend checks the same limit (and 40 000 HTML characters).
export const ORGANIZATION_ABOUT_CHARACTER_LIMIT = 8000;

// Entry for the About field in the translation step (TranslateTexts).
export function getAboutTextToTranslate(richText: boolean) {
  if (richText) {
    return {
      textKey: "info.about_html",
      rows: 9,
      headlineTextKey: "about",
      richText: true,
      richTextCharacterLimit: ORGANIZATION_ABOUT_CHARACTER_LIMIT,
    };
  }
  return {
    textKey: "info.about",
    rows: 9,
    headlineTextKey: "about",
  };
}
