import { IconButton, TextField, Tooltip, Typography } from "@mui/material";
import { styled } from "@mui/material/styles";
import HelpOutlineIcon from "@mui/icons-material/HelpOutline";
import React from "react";
import RichTextEditor from "../richText/RichTextEditor";

const Headline = styled(Typography)(({ theme }) => ({
  fontSize: 20,
  fontWeight: "bold",
  marginBottom: theme.spacing(1),
  color: theme.palette.background.default_contrastText,
}));

type Props = {
  title: string;
  helpText?: string;
  value: string;
  onChange: (_event: any, _key: string) => void;
  infoKey: string;
  // Show the shared rich-text editor instead of the plain multiline text field
  richText?: boolean;
  characterLimit?: number;
};

export default function DetailledDescriptionInput({
  title,
  helpText,
  value,
  onChange,
  infoKey,
  richText,
  characterLimit,
}: Props) {
  const handleDescriptionChange = (e) => {
    e.preventDefault();
    onChange(e, infoKey);
  };
  return (
    <div>
      <Headline color="contrast" variant="h2">
        {title}
        <Tooltip title={helpText} /*TODO(unused) className={classes.tooltip} */>
          <IconButton size="large">
            <HelpOutlineIcon />
          </IconButton>
        </Tooltip>
      </Headline>
      {richText ? (
        <RichTextEditor
          html={value || ""}
          characterLimit={characterLimit}
          // Same event shape as the text field, so callers handle both alike
          onChange={(html) => onChange({ target: { value: html } }, infoKey)}
        />
      ) : (
        <TextField
          variant="outlined"
          fullWidth
          multiline
          rows={9}
          onChange={handleDescriptionChange}
          value={value}
        />
      )}
    </div>
  );
}
