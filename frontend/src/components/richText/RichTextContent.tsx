import React from "react";
import { styled, Theme } from "@mui/material/styles";
import { getEditorStyles } from "mui-tiptap";
import { richTextImageStyles } from "./richTextImageStyles";

export const richTextContentStyles = (theme: Theme) => ({
  wordBreak: "break-word" as const,
  // Reuse the tiptap editor's own styles (margin:0 on p/headings/lists, link &
  // list styling) so the rendered text is WYSIWYG with the editor.
  ...getEditorStyles(theme),
  // The tiptap editor renders an empty paragraph (<p></p>, e.g. a blank line
  // the author created) as a visible empty line — ProseMirror injects a <br>
  // into empty blocks in the editable view. In the read-only display that <br>
  // is absent, so an empty <p> collapses to zero height. Give it one line of
  // height (via a hidden non-breaking space) so blank lines created in the
  // editor stay visible. This matches the editor without changing global CSS.
  "& p:empty::before": {
    content: '"\\00a0"',
    visibility: "hidden" as const,
  },
  "& ul, & ol": {
    paddingLeft: "1.5em",
  },
  "& iframe": {
    maxWidth: 640,
    width: "100%",
    height: "auto",
    aspectRatio: "16 / 9",
  },
  ...richTextImageStyles(theme),
});

const ContentBody = styled("div")(({ theme }) => richTextContentStyles(theme));

type Props = {
  // Sanitised HTML from the API (the backend sanitises on save)
  html: string;
  className?: string;
};

/**
 * Shared display for rich-text HTML written with RichTextEditor
 * (project description, organisation About).
 */
export default function RichTextContent({ html, className }: Props) {
  return <ContentBody className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}
