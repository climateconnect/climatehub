import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";

import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import FeedbackContext from "../context/FeedbackContext";
import OwnJoinRequest from "./OwnJoinRequest";
import { withdrawJoinRequest } from "../../../public/lib/joinRequestOperations";

jest.mock("universal-cookie", () => jest.fn().mockImplementation(() => ({ get: () => "token" })));
jest.mock("../../../public/lib/joinRequestOperations");

const mockedWithdraw = withdrawJoinRequest as jest.Mock;

function renderRow(locale = "en") {
  const showFeedbackMessage = jest.fn();
  const onWithdrawn = jest.fn();
  render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider
        value={{ locale, user: { id: 2, first_name: "Jane", last_name: "Doe" } } as any}
      >
        <FeedbackContext.Provider value={{ showFeedbackMessage } as any}>
          <OwnJoinRequest projectUrlSlug="proj" requestId={11} onWithdrawn={onWithdrawn} />
        </FeedbackContext.Provider>
      </UserContext.Provider>
    </ThemeProvider>
  );
  return { showFeedbackMessage, onWithdrawn };
}

const openConfirmation = () => {
  fireEvent.click(screen.getByRole("button", { name: "Withdraw request" }));
  expect(screen.getByText("Withdraw your request?")).toBeInTheDocument();
  expect(
    screen.getByText("The admins will be informed. You can send a new request later.")
  ).toBeInTheDocument();
};

describe("OwnJoinRequest", () => {
  beforeEach(() => mockedWithdraw.mockReset());

  it("shows the requester's name under the heading", () => {
    renderRow();
    expect(screen.getByRole("heading", { name: "Your join request" })).toBeInTheDocument();
    expect(screen.getByText("Jane Doe")).toBeInTheDocument();
  });

  it("German texts", () => {
    renderRow("de");
    expect(screen.getByText("Deine Mitmachanfrage")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Anfrage zurückziehen" }));
    expect(screen.getByRole("button", { name: "Zurückziehen" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Schließen" })).toBeInTheDocument();
  });

  it("closing changes nothing", async () => {
    const { onWithdrawn } = renderRow();
    openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() =>
      expect(screen.queryByText("Withdraw your request?")).not.toBeInTheDocument()
    );
    expect(mockedWithdraw).not.toHaveBeenCalled();
    expect(onWithdrawn).not.toHaveBeenCalled();
  });

  it("withdraws on confirm", async () => {
    mockedWithdraw.mockResolvedValue({ data: {} });
    const { showFeedbackMessage, onWithdrawn } = renderRow();
    openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(onWithdrawn).toHaveBeenCalledWith(false));
    expect(mockedWithdraw).toHaveBeenCalledWith("proj", 11, "en", "token");
    expect(showFeedbackMessage).toHaveBeenCalledWith({
      message: "Your join request has been withdrawn.",
      success: true,
    });
  });

  it("shows 'already decided' on a 409 and follows the real state", async () => {
    mockedWithdraw.mockRejectedValue({ response: { status: 409 } });
    const { showFeedbackMessage, onWithdrawn } = renderRow();
    openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    await waitFor(() => expect(onWithdrawn).toHaveBeenCalledWith(true));
    expect(showFeedbackMessage).toHaveBeenCalledWith({
      message: "Your request has already been decided.",
      error: true,
    });
  });

  it("keeps the row on other errors", async () => {
    mockedWithdraw.mockRejectedValue({ response: { status: 500 } });
    const { showFeedbackMessage, onWithdrawn } = renderRow();
    openConfirmation();
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    await waitFor(() =>
      expect(showFeedbackMessage).toHaveBeenCalledWith({
        message: "Your request could not be withdrawn. Please try again.",
        error: true,
      })
    );
    expect(onWithdrawn).not.toHaveBeenCalled();
    // the dialog stays open so the user can retry
    await waitFor(() => expect(screen.getByRole("button", { name: "Withdraw" })).toBeEnabled());
    expect(screen.getByText("Withdraw your request?")).toBeInTheDocument();
  });

  it("has one action and disables both buttons while sending", async () => {
    let resolve: (_value: any) => void = () => {};
    mockedWithdraw.mockReturnValue(new Promise((r) => (resolve = r)));
    renderRow();
    openConfirmation();
    // close icon plus one action, as in the event registration modal
    expect(
      screen.getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent)
    ).toEqual(["Close", "Withdraw"]);
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(screen.getByRole("button", { name: "Withdraw" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Close" })).toBeDisabled();
    resolve({ data: {} });
    await waitFor(() =>
      expect(screen.queryByText("Withdraw your request?")).not.toBeInTheDocument()
    );
  });
});
