// Matches real HTML tags only, so stray "<" / ">" (e.g. "I <3 climate") are kept.
const HTML_TAG_REGEX = /<\/?[a-zA-Z][^>]*>/g;

export const stripHtmlTags = (text: string): string => text.replace(HTML_TAG_REGEX, "");

/** Strips HTML tags and surrounding whitespace so user input is sent as plain text. */
export const toPlainText = (text: string): string => stripHtmlTags(text).trim();

/** Length in Unicode code points (matches Python's len()). */
export const codePointLength = (text: string): number => [...text].length;

/** Truncates to at most maxLength Unicode code points. */
export const truncateCodePoints = (text: string, maxLength: number): string =>
  [...text].slice(0, maxLength).join("");

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
};

/** Decodes common HTML entities (named + numeric). SSR-safe, no DOM needed. */
export const decodeHtmlEntities = (text: string): string =>
  text.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (match, entity: string) => {
    if (entity[0] === "#") {
      const code =
        entity[1].toLowerCase() === "x"
          ? parseInt(entity.slice(2), 16)
          : parseInt(entity.slice(1), 10);
      return Number.isFinite(code) && code <= 0x10ffff ? String.fromCodePoint(code) : match;
    }
    return NAMED_ENTITIES[entity.toLowerCase()] ?? match;
  });
