import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";

import theme from "../../../themes/theme";
import UserContext from "../../context/UserContext";
import { useFeatureToggles } from "../../featureToggle";
import Notification from "./Notification";

jest.mock("../../featureToggle");
const assign = jest.fn();
jest.mock("../../../utils/navigateTo", () => ({
  navigateTo: (url: string) => assign(url),
}));
jest.mock("universal-cookie", () => jest.fn().mockImplementation(() => ({ get: () => "token" })));

const setToggle = (enabled: boolean) =>
  (useFeatureToggles as jest.Mock).mockReturnValue({
    isEnabled: (n: string, f = false) => (n === "PROJECT_JOIN_REQUEST_CONFIRMATION" ? enabled : f),
    isLoading: false,
    toggles: {},
  });

// Types: 9 wants to join, 10 accepted, 18 declined, 19/20 accepted/declined (other admins),
// 21 withdrawn (admins)
const makeNotification = (type: number, overrides: any = {}) => ({
  id: 1,
  notification_type: type,
  membership_request_id: 42,
  membership_request_decided_by_name: null,
  membership_requester: { first_name: "Jane", last_name: "Doe", thumbnail_image: null },
  project: { name: "Solar Roof", url_slug: "solar-roof", project_type: { type_id: "project" } },
  ...overrides,
});

const context = {
  locale: "en",
  setNotificationsRead: jest.fn().mockResolvedValue(undefined),
  refreshNotifications: jest.fn().mockResolvedValue(undefined),
  hideNotification: jest.fn(),
};

const renderNotification = (notification, { locale = "en", hubUrl = undefined as any } = {}) =>
  render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ ...context, locale } as any}>
        <Notification notification={notification} hubUrl={hubUrl} />
      </UserContext.Provider>
    </ThemeProvider>
  );

const linkHref = () => screen.getByRole("link").getAttribute("href");

describe("join request notifications", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    setToggle(true);
  });

  describe("requester texts follow the project type", () => {
    it.each([
      ["project", "project"],
      ["idea", "idea"],
      ["event", "event"],
    ])("accepted, %s", (typeId, word) => {
      renderNotification(
        makeNotification(10, {
          project: {
            name: "Solar Roof",
            url_slug: "solar-roof",
            project_type: { type_id: typeId },
          },
        })
      );
      expect(
        screen.getByText(`Your request to join the team of the ${word} "Solar Roof" was accepted.`)
      ).toBeInTheDocument();
    });

    it("declined, German, event", () => {
      renderNotification(
        makeNotification(18, {
          project: {
            name: "Solar Roof",
            url_slug: "solar-roof",
            project_type: { type_id: "event" },
          },
        }),
        { locale: "de" }
      );
      expect(
        screen.getByText("Deine Mitmachanfrage für das Event „Solar Roof“ wurde abgelehnt.")
      ).toBeInTheDocument();
    });

    it("uses the project wording when the type is missing", () => {
      renderNotification(
        makeNotification(18, { project: { name: "Solar Roof", url_slug: "solar-roof" } })
      );
      expect(
        screen.getByText('Your request to join the team of the project "Solar Roof" was declined.')
      ).toBeInTheDocument();
    });
  });

  describe("links", () => {
    it("accepted links to the team tab, with hub", () => {
      renderNotification(makeNotification(10), { hubUrl: "erlangen" });
      expect(linkHref()).toBe("/projects/solar-roof?hub=erlangen#team");
    });

    it("declined links to the project page", () => {
      renderNotification(makeNotification(18));
      expect(linkHref()).toBe("/projects/solar-roof");
    });

    it("admin outcome links to the request, with hub", () => {
      renderNotification(makeNotification(19), { hubUrl: "erlangen" });
      expect(linkHref()).toBe("/projects/solar-roof?hub=erlangen&join_request=42");
    });

    it("withdrawn links to the request, with and without hub", () => {
      renderNotification(makeNotification(21), { hubUrl: "erlangen" });
      expect(linkHref()).toBe("/projects/solar-roof?hub=erlangen&join_request=42");
    });

    it("withdrawn links to the request without hub", () => {
      renderNotification(makeNotification(21));
      expect(linkHref()).toBe("/projects/solar-roof?join_request=42");
    });

    it("wants to join links to the request when the toggle is on", () => {
      renderNotification(makeNotification(9), { hubUrl: "erlangen" });
      expect(linkHref()).toBe("/projects/solar-roof?hub=erlangen&join_request=42");
    });

    it("wants to join links to the request list when the toggle is off", () => {
      setToggle(false);
      renderNotification(makeNotification(9), { hubUrl: "erlangen" });
      expect(linkHref()).toBe("/projects/solar-roof?hub=erlangen&show_join_requests=true");
    });

    it("wants to join links to the request list without a request id", () => {
      renderNotification(makeNotification(9, { membership_request_id: null }));
      expect(linkHref()).toBe("/projects/solar-roof?show_join_requests=true");
    });
  });

  describe("admin texts", () => {
    it("names who decided", () => {
      renderNotification(makeNotification(20, { membership_request_decided_by_name: "Ada Admin" }));
      expect(
        screen.getByText(`Ada Admin declined Jane Doe's request to join "Solar Roof".`)
      ).toBeInTheDocument();
    });

    it("German", () => {
      renderNotification(
        makeNotification(19, { membership_request_decided_by_name: "Ada Admin" }),
        { locale: "de" }
      );
      expect(
        screen.getByText(
          "Ada Admin hat die Mitmachanfrage von Jane Doe für „Solar Roof“ angenommen."
        )
      ).toBeInTheDocument();
    });

    it("withdrawn", () => {
      renderNotification(makeNotification(21));
      expect(
        screen.getByText('Jane Doe withdrew their request to join "Solar Roof".')
      ).toBeInTheDocument();
    });

    it("withdrawn, German", () => {
      renderNotification(makeNotification(21), { locale: "de" });
      expect(
        screen.getByText("Jane Doe hat die Mitmachanfrage für „Solar Roof“ zurückgezogen.")
      ).toBeInTheDocument();
    });

    it("withdrawn without requester data still renders", () => {
      renderNotification(makeNotification(21, { membership_requester: null }));
      expect(linkHref()).toBe("/projects/solar-roof?join_request=42");
    });

    it("falls back when the deciding admin is unknown", () => {
      renderNotification(makeNotification(19));
      expect(
        screen.getByText(`Jane Doe's request to join "Solar Roof" was accepted.`)
      ).toBeInTheDocument();
    });
  });

  describe("clicking marks read", () => {
    it.each([10, 18, 19, 20, 21])(
      "type %s: marks only this one read, then navigates",
      async (type) => {
        const notification = makeNotification(type);
        renderNotification(notification);
        fireEvent.click(screen.getByRole("link"));
        await waitFor(() => expect(assign).toHaveBeenCalledWith(linkHref()));
        expect(context.hideNotification).toHaveBeenCalledWith(1);
        expect(context.setNotificationsRead).toHaveBeenCalledWith("token", [notification], "en");
      }
    );

    it("wants to join with the toggle on", async () => {
      renderNotification(makeNotification(9));
      fireEvent.click(screen.getByRole("link"));
      await waitFor(() => expect(assign).toHaveBeenCalled());
      expect(context.setNotificationsRead).toHaveBeenCalled();
    });

    it("wants to join with the toggle off only navigates", () => {
      setToggle(false);
      renderNotification(makeNotification(9));
      fireEvent.click(screen.getByRole("link"));
      expect(context.setNotificationsRead).not.toHaveBeenCalled();
      expect(assign).not.toHaveBeenCalled();
    });

    it("a new-tab click marks read but stays on the page", () => {
      renderNotification(makeNotification(18));
      fireEvent.click(screen.getByRole("link"), { ctrlKey: true });
      expect(context.setNotificationsRead).toHaveBeenCalled();
      expect(context.hideNotification).not.toHaveBeenCalled();
      expect(assign).not.toHaveBeenCalled();
    });

    it("navigates even when marking read fails", async () => {
      context.setNotificationsRead.mockRejectedValueOnce(new Error("offline"));
      renderNotification(makeNotification(10));
      fireEvent.click(screen.getByRole("link"));
      await waitFor(() => expect(assign).toHaveBeenCalled());
    });
  });
});
