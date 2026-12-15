import React from "react";
import { render } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import RichTextContent from "./RichTextContent";

describe("RichTextContent", () => {
  it("renders the HTML with formatting, lists and embedded videos", () => {
    const { container } = render(
      <ThemeProvider theme={theme}>
        <RichTextContent
          html={
            "<p><strong>Bold</strong> text</p><ul><li><p>Item</p></li></ul>" +
            '<div data-youtube-video=""><iframe src="https://www.youtube-nocookie.com/embed/x"></iframe></div>'
          }
        />
      </ThemeProvider>
    );
    expect(container.querySelector("strong")).toHaveTextContent("Bold");
    expect(container.querySelector("li")).toHaveTextContent("Item");
    expect(container.querySelector("iframe")).toBeInTheDocument();
  });
});
