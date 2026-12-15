import React from "react";
import RichTextEditor, { DEFAULT_RICH_TEXT_CHARACTER_LIMIT } from "../richText/RichTextEditor";

export const PROJECT_DESCRIPTION_CHARACTER_LIMIT = DEFAULT_RICH_TEXT_CHARACTER_LIMIT;

type Props = {
  descriptionHtml: string;
  onChange: (_html: string) => void;
  disabled?: boolean;
  error?: string;
};

// Project description editor: the shared rich-text editor with the project limit (4 000).
export default function ProjectDescriptionEditor({ descriptionHtml, ...rest }: Props) {
  return (
    <RichTextEditor
      html={descriptionHtml}
      characterLimit={PROJECT_DESCRIPTION_CHARACTER_LIMIT}
      {...rest}
    />
  );
}
