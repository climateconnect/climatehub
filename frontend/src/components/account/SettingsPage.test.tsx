import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import SettingsPage from "./SettingsPage";

// Return the text key itself so elements can be found by key
jest.mock("../../../public/texts/texts", () => ({
  __esModule: true,
  default: () => new Proxy({}, { get: (_target, key) => String(key) }),
}));

jest.mock("../../../public/lib/apiOperations", () => ({
  ...jest.requireActual("../../../public/lib/apiOperations"),
  apiRequest: jest.fn(),
  redirect: jest.fn(),
}));

const settings = {
  email: "test@example.com",
  auth_method: "password",
  has_password: true,
  send_newsletter: false,
  email_on_private_chat_message: false,
};

function clearCookies() {
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0].trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  });
}

function renderSettingsPage() {
  const setMessage = jest.fn();
  render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ locale: "en" } as any}>
        <SettingsPage
          settings={settings}
          setSettings={jest.fn()}
          token="test-token"
          setMessage={setMessage}
        />
      </UserContext.Provider>
    </ThemeProvider>
  );
  return { setMessage };
}

function saveCookieSettings() {
  fireEvent.click(screen.getByRole("button", { name: "change_cookie_settings" }));
}

describe("SettingsPage cookie preferences", () => {
  beforeEach(() => {
    clearCookies();
    window.scrollTo = jest.fn();
  });

  afterEach(() => {
    clearCookies();
  });

  it("removes the statistics consent and non-essential cookies when unchecked", () => {
    document.cookie = "acceptedNecessary=true; path=/";
    document.cookie = "acceptedStatistics=true; path=/";
    document.cookie = "_ga=GA1.1.123; path=/";
    const { setMessage } = renderSettingsPage();

    const checkbox = screen.getByRole("checkbox", { name: "accepted_statistics_text" });
    expect(checkbox).toBeChecked();
    fireEvent.click(checkbox);
    saveCookieSettings();

    expect(document.cookie).not.toContain("acceptedStatistics");
    expect(document.cookie).not.toContain("_ga");
    expect(document.cookie).toContain("acceptedNecessary=true");
    expect(setMessage).toHaveBeenCalledWith("cookie_settings_successfully_updated");
  });

  it("sets the statistics consent when checked", () => {
    document.cookie = "acceptedNecessary=true; path=/";
    const { setMessage } = renderSettingsPage();

    const checkbox = screen.getByRole("checkbox", { name: "accepted_statistics_text" });
    expect(checkbox).not.toBeChecked();
    fireEvent.click(checkbox);
    saveCookieSettings();

    expect(document.cookie).toContain("acceptedStatistics=true");
    expect(setMessage).toHaveBeenCalledWith("cookie_settings_successfully_updated");
  });

  it("reports no changes when the existing consent is saved unchanged", () => {
    document.cookie = "acceptedStatistics=true; path=/";
    const { setMessage } = renderSettingsPage();

    saveCookieSettings();

    expect(setMessage).not.toHaveBeenCalled();
    expect(screen.getByText("you_havent_made_any_changes")).toBeInTheDocument();
  });
});
