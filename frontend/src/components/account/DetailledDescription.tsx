import { Typography } from "@mui/material";
import { styled } from "@mui/material/styles";
import React from "react";
import MessageContent from "../communication/MessageContent";
import RichTextContent from "../richText/RichTextContent";

const Headline = styled(Typography)(({ theme }) => ({
  fontSize: 23,
  fontWeight: "bold",
  marginBottom: theme.spacing(2),
  color: theme.palette.background.default_contrastText,
}));

type Props = {
  title: string;
  value: string;
  className?: string;
  // value is sanitised HTML from the rich-text editor
  richText?: boolean;
};

export default function DetailledDescription({ title, value, className, richText }: Props) {
  return (
    <div className={className}>
      <Headline variant="h2">{title}</Headline>
      {richText ? <RichTextContent html={value} /> : <MessageContent content={value} />}
    </div>
  );
}
