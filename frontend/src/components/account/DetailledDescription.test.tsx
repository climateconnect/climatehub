import React from "react";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import DetailledDescription from "./DetailledDescription";

jest.mock("../communication/MessageContent", () => ({
  __esModule: true,
  default: ({ content }: any) => <div data-testid="message-content">{content}</div>,
}));

function renderDescription(props: any) {
  return render(
    <ThemeProvider theme={theme}>
      <DetailledDescription title="About" {...props} />
    </ThemeProvider>
  );
}

describe("DetailledDescription", () => {
  it("renders plain text with MessageContent by default", () => {
    renderDescription({ value: "<b>plain</b>" });
    expect(screen.getByTestId("message-content")).toHaveTextContent("<b>plain</b>");
  });

  it("renders HTML with the shared rich-text display when richText is set", () => {
    const { container } = renderDescription({ value: "<p><b>rich</b></p>", richText: true });
    expect(screen.queryByTestId("message-content")).not.toBeInTheDocument();
    expect(container.querySelector("b")).toHaveTextContent("rich");
  });
});
