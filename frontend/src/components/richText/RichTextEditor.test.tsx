import React from "react";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import RichTextEditor from "./RichTextEditor";

const defaultContext = {
  locale: "en" as any,
  user: null,
  locales: [],
  pathName: "/",
  donationGoals: [],
};

function renderEditor(props: Partial<React.ComponentProps<typeof RichTextEditor>> = {}) {
  return render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={defaultContext as any}>
        <RichTextEditor html="" onChange={jest.fn()} {...props} />
      </UserContext.Provider>
    </ThemeProvider>
  );
}

describe("RichTextEditor", () => {
  it("uses the project limit (4000) by default", () => {
    renderEditor();
    expect(screen.getByText(/0\/4000/)).toBeInTheDocument();
  });

  it("shows the given character limit in the counter", () => {
    renderEditor({ characterLimit: 8000 });
    expect(screen.getByText(/0\/8000/)).toBeInTheDocument();
    expect(screen.queryByText(/\/4000/)).not.toBeInTheDocument();
  });

  it("renders the full toolbar (bold, italic, lists, link, YouTube, image)", () => {
    renderEditor();
    expect(screen.getByLabelText(/Bold/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Italic/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Bulleted list/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Ordered list/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Insert YouTube video/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/Insert image/i)).toBeInTheDocument();
  });

  it("hides toolbar and counter when disabled", () => {
    renderEditor({ disabled: true, characterLimit: 8000 });
    expect(screen.queryByLabelText(/Insert YouTube video/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\/8000/)).not.toBeInTheDocument();
  });

  it("renders the error text", () => {
    renderEditor({ error: "Too long" });
    expect(screen.getByText("Too long")).toBeInTheDocument();
  });
});
