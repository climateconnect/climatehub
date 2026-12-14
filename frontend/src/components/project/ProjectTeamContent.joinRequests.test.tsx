import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";

import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import { useFeatureToggles } from "../featureToggle";
import ProjectTeamContent from "./ProjectTeamContent";
import { getMembershipRequests } from "../../../public/lib/projectOperations";
import ROLE_TYPES from "../../../public/data/role_types";

let mockQuery: any = {};
const mockReplace = jest.fn();
jest.mock("next/router", () => ({
  useRouter: () => ({
    query: mockQuery,
    pathname: "/projects/[id]",
    asPath: "/projects/proj",
    replace: mockReplace,
  }),
}));
jest.mock("universal-cookie", () => jest.fn().mockImplementation(() => ({ get: () => "token" })));
jest.mock("../featureToggle");
jest.mock("../../../public/lib/projectOperations");
jest.mock("./JoinRequestDetailDialog", () => ({
  __esModule: true,
  default: ({ open, requestId, onClose, onDecided }) =>
    open ? (
      <div>
        dialog-{requestId}
        <button onClick={onClose}>close-dialog</button>
        <button onClick={() => onDecided("approve")}>approve-dialog</button>
      </div>
    ) : null,
}));
jest.mock("../../../public/lib/joinRequestOperations");
jest.mock("./OwnJoinRequest", () => ({
  __esModule: true,
  default: ({ requestId, onWithdrawn }) => (
    <div>
      own-request-{requestId}
      <button onClick={() => onWithdrawn(false)}>withdrawn</button>
      <button onClick={() => onWithdrawn(true)}>already-decided</button>
    </div>
  ),
}));
jest.mock("./../profile/ProfilePreviews", () => ({ __esModule: true, default: () => null }));

const setToggle = (enabled: boolean) =>
  (useFeatureToggles as jest.Mock).mockReturnValue({
    isEnabled: (n: string, f = false) => (n === "PROJECT_JOIN_REQUEST_CONFIRMATION" ? enabled : f),
    isLoading: false,
    toggles: {},
  });

const project = (permission) => ({
  url_slug: "proj",
  team: [{ id: 1, permission }],
});

const renderTeam = (permission, onMembersRefreshed = jest.fn()) =>
  render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ locale: "en", user: { id: 1 } } as any}>
        <ProjectTeamContent project={project(permission)} onMembersRefreshed={onMembersRefreshed} />
      </UserContext.Provider>
    </ThemeProvider>
  );

describe("ProjectTeamContent join requests", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery = {};
    (getMembershipRequests as jest.Mock).mockResolvedValue([
      { id: 5, user_profile: { url_slug: "a", first_name: "Alice", last_name: "A" } },
    ]);
  });

  it("shows the list for admins when the toggle is on", async () => {
    setToggle(true);
    renderTeam(ROLE_TYPES.all_type);
    expect(await screen.findByText("Alice A")).toBeInTheDocument();
  });

  it("hides the list for non-admins", async () => {
    setToggle(true);
    renderTeam(ROLE_TYPES.read_only_type);
    await waitFor(() => expect(screen.queryByText("Alice A")).not.toBeInTheDocument());
    expect(getMembershipRequests).not.toHaveBeenCalled();
  });

  it("hides the list and ignores the param when the toggle is off", () => {
    setToggle(false);
    mockQuery = { join_request: "9" };
    renderTeam(ROLE_TYPES.all_type);
    expect(screen.queryByText("Alice A")).not.toBeInTheDocument();
    expect(screen.queryByText("dialog-9")).not.toBeInTheDocument();
  });

  it("opens the dialog from the join_request param", async () => {
    setToggle(true);
    mockQuery = { join_request: "9" };
    renderTeam(ROLE_TYPES.all_type);
    expect(await screen.findByText("dialog-9")).toBeInTheDocument();
  });

  it("removes the param and keeps the hash when the dialog is closed", async () => {
    setToggle(true);
    mockQuery = { join_request: "9" };
    window.history.replaceState(null, "", "/projects/proj?foo=1&join_request=9#team");
    renderTeam(ROLE_TYPES.all_type);
    fireEvent.click(await screen.findByText("close-dialog"));
    expect(screen.queryByText("dialog-9")).not.toBeInTheDocument();
    expect(window.location.pathname + window.location.search + window.location.hash).toBe(
      "/projects/proj?foo=1#team"
    );
    // No route change, so the page isn't reloaded or re-rendered.
    expect(mockReplace).not.toHaveBeenCalled();
    window.history.replaceState(null, "", "/");
  });

  it("opens the dialog from the list without changing the URL", async () => {
    setToggle(true);
    window.history.replaceState(null, "", "/projects/proj#team");
    renderTeam(ROLE_TYPES.all_type);
    fireEvent.click(await screen.findByText("Alice A"));
    expect(await screen.findByText("dialog-5")).toBeInTheDocument();
    expect(window.location.search).toBe("");
    expect(mockReplace).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("close-dialog"));
    expect(screen.queryByText("dialog-5")).not.toBeInTheDocument();
    window.history.replaceState(null, "", "/");
  });

  it("reloads the list and refreshes members after an approval", async () => {
    setToggle(true);
    mockQuery = { join_request: "9" };
    const onMembersRefreshed = jest.fn();
    const changed = jest.fn();
    window.addEventListener("join-requests-changed", changed);
    renderTeam(ROLE_TYPES.all_type, onMembersRefreshed);
    fireEvent.click(await screen.findByText("approve-dialog"));
    await waitFor(() => expect(onMembersRefreshed).toHaveBeenCalled());
    expect(getMembershipRequests).toHaveBeenCalledTimes(2);
    expect(changed).toHaveBeenCalled();
    window.removeEventListener("join-requests-changed", changed);
  });
});

describe("ProjectTeamContent join button", () => {
  const renderWithJoin = (user, projectOverrides = {}) =>
    render(
      <ThemeProvider theme={theme}>
        <UserContext.Provider value={{ locale: "en", user } as any}>
          <ProjectTeamContent
            project={{ ...project(ROLE_TYPES.all_type), ...projectOverrides }}
            handleSendProjectJoinRequest={jest.fn()}
            requestedToJoinProject={false}
          />
        </UserContext.Provider>
      </ThemeProvider>
    );

  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery = {};
    setToggle(false);
    (getMembershipRequests as jest.Mock).mockResolvedValue([]);
  });

  it("shows the button to logged-in users who are not on the team", () => {
    renderWithJoin({ id: 2 });
    expect(screen.getByRole("button", { name: "Join" })).toBeInTheDocument();
  });

  it("shows the button to logged-out users", () => {
    renderWithJoin(null);
    expect(screen.getByRole("button", { name: "Join" })).toBeInTheDocument();
  });

  it("hides the button for team members", () => {
    renderWithJoin({ id: 1 });
    expect(screen.queryByRole("button", { name: "Join" })).not.toBeInTheDocument();
  });

  it("hides the button on events", () => {
    renderWithJoin({ id: 2 }, { project_type: { type_id: "event" } });
    expect(screen.queryByRole("button", { name: "Join" })).not.toBeInTheDocument();
  });
});

describe("ProjectTeamContent own join request", () => {
  const renderOwn = ({
    openJoinRequestId = 11 as number | null,
    requested = true,
    onJoinRequestWithdrawn = jest.fn(),
    onMembersRefreshed = jest.fn(),
  } = {}) => {
    render(
      <ThemeProvider theme={theme}>
        <UserContext.Provider value={{ locale: "en", user: { id: 2 } } as any}>
          <ProjectTeamContent
            project={project(ROLE_TYPES.all_type)}
            handleSendProjectJoinRequest={jest.fn()}
            requestedToJoinProject={requested}
            openJoinRequestId={openJoinRequestId}
            onJoinRequestWithdrawn={onJoinRequestWithdrawn}
            onMembersRefreshed={onMembersRefreshed}
          />
        </UserContext.Provider>
      </ThemeProvider>
    );
    return { onJoinRequestWithdrawn, onMembersRefreshed };
  };

  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery = {};
    (getMembershipRequests as jest.Mock).mockResolvedValue([]);
  });

  it("shows the row to the requester when the toggle is on", () => {
    setToggle(true);
    renderOwn();
    expect(screen.getByText("own-request-11")).toBeInTheDocument();
    // the requester is no admin, so the admin list isn't loaded
    expect(getMembershipRequests).not.toHaveBeenCalled();
  });

  it("hides the row when the toggle is off", () => {
    setToggle(false);
    renderOwn();
    expect(screen.queryByText("own-request-11")).not.toBeInTheDocument();
  });

  it("hides the row without an open request", () => {
    setToggle(true);
    renderOwn({ openJoinRequestId: null, requested: false });
    expect(screen.queryByText(/own-request/)).not.toBeInTheDocument();
  });

  it("clears the requested state after a withdraw", () => {
    setToggle(true);
    const { onJoinRequestWithdrawn, onMembersRefreshed } = renderOwn();
    fireEvent.click(screen.getByText("withdrawn"));
    expect(onJoinRequestWithdrawn).toHaveBeenCalled();
    expect(onMembersRefreshed).not.toHaveBeenCalled();
  });

  it("clears the requested state and refreshes the team after a 409", async () => {
    setToggle(true);
    const { onJoinRequestWithdrawn, onMembersRefreshed } = renderOwn();
    fireEvent.click(screen.getByText("already-decided"));
    expect(onJoinRequestWithdrawn).toHaveBeenCalled();
    await waitFor(() => expect(onMembersRefreshed).toHaveBeenCalled());
  });
});

describe("ProjectTeamContent marking notifications read", () => {
  // Types: 9 = join_project_request, 10 = project_join_request_approved, 19 = ..._approved_admins
  const notification = (id, type, requestId) => ({
    id,
    notification_type: type,
    membership_request_id: requestId,
    project: { url_slug: "proj" },
  });

  const renderWithNotifications = (notifications) => {
    const setNotificationsRead = jest.fn().mockResolvedValue(undefined);
    const refreshNotifications = jest.fn().mockResolvedValue(undefined);
    render(
      <ThemeProvider theme={theme}>
        <UserContext.Provider
          value={
            {
              locale: "en",
              user: { id: 1 },
              notifications,
              setNotificationsRead,
              refreshNotifications,
            } as any
          }
        >
          <ProjectTeamContent project={project(ROLE_TYPES.all_type)} />
        </UserContext.Provider>
      </ThemeProvider>
    );
    return setNotificationsRead;
  };

  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery = {};
    (getMembershipRequests as jest.Mock).mockResolvedValue([]);
  });

  it("does not mark the approval notification read when the team tab mounts", async () => {
    setToggle(true);
    const setNotificationsRead = renderWithNotifications([notification(1, 10, 9)]);
    await waitFor(() => expect(getMembershipRequests).toHaveBeenCalled());
    expect(setNotificationsRead).not.toHaveBeenCalled();
  });

  it("marks only the opened request's 'wants to join' notification read", async () => {
    setToggle(true);
    mockQuery = { join_request: "9" };
    const opened = notification(1, 9, 9);
    const setNotificationsRead = renderWithNotifications([
      opened,
      notification(2, 9, 8),
      notification(3, 19, 9),
      notification(4, 21, 9),
    ]);
    await waitFor(() => expect(setNotificationsRead).toHaveBeenCalledTimes(1));
    expect(setNotificationsRead).toHaveBeenCalledWith("token", [opened], "en");
  });

  it("does not retry when the notification comes back unread", async () => {
    setToggle(true);
    mockQuery = { join_request: "9" };
    const setNotificationsRead = jest.fn().mockResolvedValue(undefined);
    const ui = (notifications) => (
      <ThemeProvider theme={theme}>
        <UserContext.Provider
          value={
            {
              locale: "en",
              user: { id: 1 },
              notifications,
              setNotificationsRead,
              refreshNotifications: jest.fn().mockResolvedValue(undefined),
            } as any
          }
        >
          <ProjectTeamContent project={project(ROLE_TYPES.all_type)} />
        </UserContext.Provider>
      </ThemeProvider>
    );
    const { rerender } = render(ui([notification(1, 9, 9)]));
    await waitFor(() => expect(setNotificationsRead).toHaveBeenCalledTimes(1));
    // A failed read call leaves it unread; the refresh returns a new list with it.
    rerender(ui([notification(1, 9, 9)]));
    await waitFor(() => expect(getMembershipRequests).toHaveBeenCalled());
    expect(setNotificationsRead).toHaveBeenCalledTimes(1);
  });

  it("marks nothing read without an opened request", async () => {
    setToggle(true);
    const setNotificationsRead = renderWithNotifications([notification(1, 9, 9)]);
    await waitFor(() => expect(getMembershipRequests).toHaveBeenCalled());
    expect(setNotificationsRead).not.toHaveBeenCalled();
  });

  it("marks nothing read when the toggle is off", () => {
    setToggle(false);
    mockQuery = { join_request: "9" };
    const setNotificationsRead = renderWithNotifications([notification(1, 9, 9)]);
    expect(setNotificationsRead).not.toHaveBeenCalled();
  });
});

describe("ProjectTeamContent leave button", () => {
  const renderWithLeave = (user, leaveProject = jest.fn()) => {
    render(
      <ThemeProvider theme={theme}>
        <UserContext.Provider value={{ locale: "en", user } as any}>
          <ProjectTeamContent
            project={project(ROLE_TYPES.read_only_type)}
            leaveProject={leaveProject}
          />
        </UserContext.Provider>
      </ThemeProvider>
    );
    return leaveProject;
  };

  beforeEach(() => {
    jest.clearAllMocks();
    mockQuery = {};
    setToggle(false);
    (getMembershipRequests as jest.Mock).mockResolvedValue([]);
  });

  it("lets team members leave", () => {
    const leaveProject = renderWithLeave({ id: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Leave team" }));
    expect(leaveProject).toHaveBeenCalled();
  });

  it("is hidden for people who are not on the team", () => {
    renderWithLeave({ id: 2 });
    expect(screen.queryByRole("button", { name: "Leave team" })).not.toBeInTheDocument();
  });
});
