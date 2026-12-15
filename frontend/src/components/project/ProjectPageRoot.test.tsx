import React from "react";
import { act, render, screen, fireEvent, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import FeedbackContext from "../context/FeedbackContext";
import ROLE_TYPES from "../../../public/data/role_types";
import ProjectPageRoot from "./ProjectPageRoot";

// ---------------------------------------------------------------------------
// Mocks
// ---------------------------------------------------------------------------

jest.mock("universal-cookie", () => {
  return jest.fn(() => ({ get: jest.fn(() => "test-token") }));
});

const mockApiRequest = jest.fn();
const mockRedirect = jest.fn();
jest.mock("../../../public/lib/apiOperations", () => ({
  ...jest.requireActual("../../../public/lib/apiOperations"),
  apiRequest: (...args: any[]) => mockApiRequest(...args),
  redirect: (...args: any[]) => mockRedirect(...args),
}));

const mockRouterPush = jest.fn();
jest.mock("next/router", () => ({
  useRouter: () => ({
    locale: "en",
    query: {},
    asPath: "/projects/test-project",
    push: mockRouterPush,
  }),
}));

// use-long-press ships untranspiled ESM; the long-press bindings only reach the
// stubbed interaction buttons
jest.mock("use-long-press", () => ({
  useLongPress: () => () => ({}),
}));

// Heavy child components are stubbed; the contact trigger is the part under test
jest.mock("./ProjectOverview", () => {
  return {
    __esModule: true,
    default: ({ handleClickContact }: any) => (
      <button onClick={handleClickContact}>Contact creator</button>
    ),
  };
});
jest.mock("./Buttons/ProjectInteractionButtons", () => ({ __esModule: true, default: () => null }));
const mockProjectContent = jest.fn((_props: any) => null);
jest.mock("./ProjectContent", () => ({
  __esModule: true,
  default: (props: any) => mockProjectContent(props),
}));
jest.mock("./ProjectRegistrationsContent", () => ({ __esModule: true, default: () => null }));
jest.mock("./ProjectTeamContent", () => ({ __esModule: true, default: () => null }));
jest.mock("./ProjectCommentsContent", () => ({ __esModule: true, default: () => null }));
jest.mock("./ProjectSideBar", () => ({ __esModule: true, default: () => null }));
jest.mock("../calendar/ProjectAddToCalendarButton", () => ({
  __esModule: true,
  default: () => null,
}));
jest.mock("../shareContent/ProjectSocialMediaShareButton", () => ({
  __esModule: true,
  ProjectSocialMediaShareButton: () => null,
  default: () => null,
}));
jest.mock("./EventRegistrationModal", () => ({ __esModule: true, default: () => null }));
jest.mock("./CancelRegistrationModal", () => ({ __esModule: true, default: () => null }));
jest.mock("./ViewRegistrationAnswersModal", () => ({ __esModule: true, default: () => null }));

let mockToggles = { joinRequests: false, isLoading: false };
jest.mock("../featureToggle", () => ({
  useFeatureToggles: () => ({
    isEnabled: (name: string, fallback = false) =>
      name === "PROJECT_JOIN_REQUEST_CONFIRMATION" ? mockToggles.joinRequests : fallback,
    isLoading: mockToggles.isLoading,
    toggles: {},
  }),
}));

// IntersectionObserver is not available in JSDOM (used by useChatScroll)
beforeAll(() => {
  global.IntersectionObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as any;
});

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

const me = { id: 2, url_slug: "me", first_name: "My", last_name: "Self" };

const creator = {
  id: 1,
  url_slug: "jane-doe",
  first_name: "Jane",
  last_name: "Doe",
  name: "Jane Doe",
  thumbnail_image: null,
  permission: ROLE_TYPES.all_type,
  role: { role_type: 100, name: "Project organizer" },
};

function makeProject(overrides: any = {}) {
  return {
    url_slug: "test-project",
    name: "Test Project",
    comments: [],
    team: [creator],
    project_type: { type_id: "project" },
    registration_config: null,
    ...overrides,
  };
}

const userContextValue = {
  locale: "en" as any,
  user: me,
  pathName: "/projects/test-project",
  notifications: [],
  setNotificationsRead: jest.fn(),
  refreshNotifications: jest.fn(),
  isLoading: false,
  ReactGA: undefined,
};

const mockShowFeedbackMessage = jest.fn();

function renderProjectPage({
  project = makeProject(),
  user = me,
  isLoading = false,
  notifications = [],
  onMembersRefreshed = jest.fn(),
}: {
  project?: any;
  user?: any;
  isLoading?: boolean;
  notifications?: any[];
  onMembersRefreshed?: () => any;
} = {}) {
  return render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ ...userContextValue, user, isLoading, notifications } as any}>
        <FeedbackContext.Provider value={{ showFeedbackMessage: mockShowFeedbackMessage }}>
          <ProjectPageRoot
            project={project}
            setMessage={jest.fn()}
            isUserFollowing={false}
            isUserLiking={false}
            setCurComments={jest.fn()}
            followingChangePending={false}
            likingChangePending={false}
            projectAdmin={creator}
            numberOfLikes={0}
            numberOfFollowers={0}
            handleLike={jest.fn()}
            handleFollow={jest.fn()}
            similarProjects={[]}
            showSimilarProjects={false}
            handleHideContent={jest.fn()}
            requestedToJoinProject={false}
            handleJoinRequest={jest.fn()}
            hubSupporters={[]}
            hubPage={null}
            siblingProjects={[]}
            isWasseraktionswochenEnabled={false}
            isRegistered={false}
            hasAttended={false}
            adminCancelled={false}
            onMembersRefreshed={onMembersRefreshed}
          />
        </FeedbackContext.Provider>
      </UserContext.Provider>
    </ThemeProvider>
  );
}

function mockChatApiResponses(messages: any[] = []) {
  mockApiRequest.mockImplementation(({ method, url }: any) => {
    if (method === "post" && url === "/api/start_private_chat/") {
      return Promise.resolve({ data: { chat_uuid: "chat-1", id: 5 } });
    }
    if (method === "get" && url === "/api/chat/chat-1/") {
      return Promise.resolve({
        data: {
          participants: [
            { user_profile: creator, role: { role_type: 100 }, participant_id: 1 },
            { user_profile: me, role: { role_type: 100 }, participant_id: 2 },
          ],
          user: { id: me.id },
          name: "",
          id: 5,
          related_idea: null,
        },
      });
    }
    if (method === "get" && url?.includes("/api/messages/")) {
      return Promise.resolve({ data: { results: messages, next: null } });
    }
    if (method === "get" && url === "/roles/") {
      return Promise.resolve({
        data: { results: [{ role_type: 100, name: "Project organizer" }] },
      });
    }
    return Promise.reject(new Error("Unexpected api call: " + method + " " + url));
  });
}

function setWindowUrl(path: string) {
  window.history.replaceState(null, "", path);
}

// ---------------------------------------------------------------------------
// Setup
// ---------------------------------------------------------------------------

beforeEach(() => {
  jest.clearAllMocks();
  mockToggles = { joinRequests: false, isLoading: false };
  window.location.hash = "";
  mockChatApiResponses();
  setWindowUrl("/projects/test-project");
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("ProjectPageRoot contact chat drawer", () => {
  describe("contact click", () => {
    it("opens the chat drawer instead of navigating to the chat page", async () => {
      renderProjectPage();
      fireEvent.click(screen.getByRole("button", { name: /contact creator/i }));

      await waitFor(() => expect(screen.getByText("Jane Doe")).toBeInTheDocument());
      expect(screen.getByText("Contact person")).toBeInTheDocument();
      expect(mockRouterPush).not.toHaveBeenCalled();
    });

    it("uses event wording and the event owner role for event projects", async () => {
      renderProjectPage({ project: makeProject({ project_type: { type_id: "event" } }) });
      fireEvent.click(screen.getByRole("button", { name: /contact creator/i }));

      await waitFor(() => expect(screen.getByText("Contact person")).toBeInTheDocument());
      await waitFor(() =>
        expect(
          screen.getByText(
            "This is the very beginning of your conversation about the event “Test Project” with Jane Doe."
          )
        ).toBeInTheDocument()
      );
    });
  });

  describe("auto-open deep link", () => {
    it("opens the drawer automatically for a logged-in user", async () => {
      setWindowUrl("/projects/test-project?openContactChat=true");
      renderProjectPage();

      await waitFor(() => expect(screen.getByText("Jane Doe")).toBeInTheDocument());
    });

    it("does not open the drawer on a plain visit", async () => {
      renderProjectPage();

      await new Promise((resolve) => setTimeout(resolve, 50));
      expect(screen.queryByText("Jane Doe")).not.toBeInTheDocument();
      const startCall = mockApiRequest.mock.calls.find(
        (call: any[]) => call[0].url === "/api/start_private_chat/"
      );
      expect(startCall).toBeUndefined();
    });

    it("redirects a logged-out user to sign-in, preserving the current URL", async () => {
      setWindowUrl("/projects/test-project?openContactChat=true");
      renderProjectPage({ user: null });

      await waitFor(() => expect(mockRedirect).toHaveBeenCalled());
      expect(mockRedirect).toHaveBeenCalledWith(
        "/signin",
        expect.objectContaining({
          redirect: "projects/test-project?openContactChat=true",
          errorMessage: expect.any(String),
        })
      );
    });
  });

  describe("logged-out contact click", () => {
    it("redirects to sign-in with the auto-open flag so the drawer opens after login", async () => {
      renderProjectPage({ user: null });
      fireEvent.click(screen.getByRole("button", { name: /contact creator/i }));

      await waitFor(() => expect(mockRedirect).toHaveBeenCalled());
      expect(mockRedirect).toHaveBeenCalledWith(
        "/signin",
        expect.objectContaining({
          redirect: "projects/test-project?openContactChat=true",
          errorMessage: expect.any(String),
        })
      );
    });

    it("keeps the auto-open flag before the hash when a tab hash is present", async () => {
      setWindowUrl("/projects/test-project#team");
      renderProjectPage({ user: null });
      fireEvent.click(screen.getByRole("button", { name: /contact creator/i }));

      await waitFor(() => expect(mockRedirect).toHaveBeenCalled());
      expect(mockRedirect).toHaveBeenCalledWith(
        "/signin",
        expect.objectContaining({
          redirect: "projects/test-project?openContactChat=true#team",
        })
      );
    });
  });
});

describe("ProjectPageRoot show_join_requests link", () => {
  const lastProjectContentProps = () =>
    mockProjectContent.mock.calls[mockProjectContent.mock.calls.length - 1][0];
  const teamTab = () => screen.getByRole("tab", { name: /team/i });

  it("opens the legacy requesters modal when the toggle is off", async () => {
    setWindowUrl("/projects/test-project?show_join_requests=true");
    renderProjectPage();

    await waitFor(() => expect(lastProjectContentProps().showRequesters).toBe(true));
    expect(teamTab()).toHaveAttribute("aria-selected", "false");
  });

  it("switches to the team tab instead of the legacy modal when the toggle is on", async () => {
    mockToggles = { joinRequests: true, isLoading: false };
    setWindowUrl("/projects/test-project?show_join_requests=true");
    renderProjectPage();

    await waitFor(() => expect(teamTab()).toHaveAttribute("aria-selected", "true"));
    expect(window.location.hash).toBe("#team");
    expect(lastProjectContentProps().showRequesters).toBe(false);
  });

  it("waits for the feature toggles before handling the param", async () => {
    mockToggles = { joinRequests: false, isLoading: true };
    setWindowUrl("/projects/test-project?show_join_requests=true");
    renderProjectPage();

    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(lastProjectContentProps().showRequesters).toBe(false);
    expect(teamTab()).toHaveAttribute("aria-selected", "false");
  });

  it("sends the side button to the team tab when the toggle is on", async () => {
    mockToggles = { joinRequests: true, isLoading: false };
    renderProjectPage();

    act(() => lastProjectContentProps().toggleShowRequests());

    await waitFor(() => expect(teamTab()).toHaveAttribute("aria-selected", "true"));
    expect(lastProjectContentProps().showRequesters).toBe(false);
  });

  describe("marking the 'wants to join' notifications read", () => {
    // Type 9 = join_project_request
    const wantsToJoin = {
      id: 7,
      notification_type: 9,
      membership_request_id: 3,
      project: { url_slug: "test-project" },
    };

    beforeEach(() => userContextValue.setNotificationsRead.mockClear());

    it("leaves them unread when the toggle is on", async () => {
      mockToggles = { joinRequests: true, isLoading: false };
      setWindowUrl("/projects/test-project?show_join_requests=true");
      renderProjectPage({ notifications: [wantsToJoin] });

      await waitFor(() => expect(teamTab()).toHaveAttribute("aria-selected", "true"));
      act(() => lastProjectContentProps().toggleShowRequests());
      expect(userContextValue.setNotificationsRead).not.toHaveBeenCalled();
    });

    it("marks them read with the legacy modal when the toggle is off", async () => {
      setWindowUrl("/projects/test-project?show_join_requests=true");
      renderProjectPage({ notifications: [wantsToJoin] });

      await waitFor(() => expect(userContextValue.setNotificationsRead).toHaveBeenCalled());
      expect(userContextValue.setNotificationsRead.mock.calls[0][1]).toEqual([wantsToJoin]);
    });
  });
});

describe("ProjectPageRoot leaving the team", () => {
  const lastProjectContentProps = () =>
    mockProjectContent.mock.calls[mockProjectContent.mock.calls.length - 1][0];
  const member = { ...me, permission: ROLE_TYPES.read_only_type };

  const leave = async (onMembersRefreshed = jest.fn(), leaveResult?: Promise<any>) => {
    mockShowFeedbackMessage.mockClear();
    mockRedirect.mockClear();
    mockApiRequest.mockImplementation(({ url }: any) =>
      url === "/api/projects/test-project/leave/"
        ? leaveResult ?? Promise.resolve({ status: 200, data: {} })
        : Promise.resolve({ data: {} })
    );
    renderProjectPage({ project: makeProject({ team: [creator, member] }), onMembersRefreshed });
    act(() => lastProjectContentProps().leaveProject());
    expect(await screen.findByText("Leave team?")).toBeInTheDocument();
    expect(
      screen.getByText("Are you sure you want to leave this project team?")
    ).toBeInTheDocument();
    fireEvent.click(await screen.findByRole("button", { name: "Yes" }));
    await waitFor(() => expect(mockShowFeedbackMessage).toHaveBeenCalled());
  };

  it("shows the success in the snackbar and reloads the team in place", async () => {
    window.location.hash = "#team";
    const onMembersRefreshed = jest.fn().mockResolvedValue(undefined);
    await leave(onMembersRefreshed);
    expect(mockShowFeedbackMessage).toHaveBeenCalledWith({
      message: "You have left the project team.",
      success: true,
    });
    await waitFor(() => expect(onMembersRefreshed).toHaveBeenCalled());
    // no navigation, so the user stays on the tab and no ?message ends up in the URL
    expect(mockRedirect).not.toHaveBeenCalled();
    expect(window.location.hash).toBe("#team");
    expect(window.location.search).toBe("");
  });

  it("shows the backend error in the snackbar", async () => {
    const onMembersRefreshed = jest.fn();
    await leave(
      onMembersRefreshed,
      Promise.reject({ response: { status: 400, data: { message: "Nope" } } })
    );
    expect(mockShowFeedbackMessage).toHaveBeenCalledWith({ message: "Nope", error: true });
    expect(onMembersRefreshed).not.toHaveBeenCalled();
  });
});
