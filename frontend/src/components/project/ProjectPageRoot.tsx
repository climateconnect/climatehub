import { Container, Tab, Tabs, Typography } from "@mui/material";
import { Theme, styled } from "@mui/material/styles";
import useMediaQuery from "@mui/material/useMediaQuery";
import React, { useContext, useEffect, useRef, useState, useMemo } from "react";
import Cookies from "universal-cookie";
import { useLongPress } from "use-long-press";
import ROLE_TYPES from "../../../public/data/role_types";
import { apiRequest, redirect, getRedirectUrl } from "../../../public/lib/apiOperations";
import { getParams } from "../../../public/lib/generalOperations";
import getTexts from "../../../public/texts/texts";
import { NOTIFICATION_TYPES } from "../communication/notifications/Notification";
import FeedbackContext from "../context/FeedbackContext";
import UserContext from "../context/UserContext";
import ConfirmDialog from "../dialogs/ConfirmDialog";
import ElementOnScreen from "../hooks/ElementOnScreen";
import ElementSpaceToRight from "../hooks/ElementSpaceToRight";
import { useFeatureToggles } from "../featureToggle";
import ProjectInteractionButtons from "./Buttons/ProjectInteractionButtons";
import ProjectCommentsContent from "./ProjectCommentsContent";
import ProjectContent from "./ProjectContent";
import ProjectOverview from "./ProjectOverview";
import ProjectSideBar from "./ProjectSideBar";
import ProjectTeamContent from "./ProjectTeamContent";
import ChatDrawer from "../communication/chat/ChatDrawer";
import { ProjectSocialMediaShareButton } from "../shareContent/ProjectSocialMediaShareButton";
import ProjectAddToCalendarButton from "../calendar/ProjectAddToCalendarButton";
import { trackGA4Event } from "../../utils/analytics";
import { replaceUrlKeepingRouterState } from "../../utils/replaceUrl";
import ProjectRegistrationsContent from "./ProjectRegistrationsContent";
import EventRegistrationModal from "./EventRegistrationModal";
import CancelRegistrationModal from "./CancelRegistrationModal";
import ViewRegistrationAnswersModal from "./ViewRegistrationAnswersModal";

// The component renders no nested ThemeProvider, so the material theme is the same one the old
// `makeStyles` hook saw.
const Root = styled("div")(({ theme }) => ({
  textAlign: "center",
  color: theme.palette.grey[800],
  position: "relative",
}));

const TabsContainerWithoutPadding = styled(Container)(({ theme }) => ({
  padding: 0,
  display: "flex",
  justifyContent: "space-between",
  alignItems: "center",
  borderBottom: `1px solid ${theme.palette.grey[500]}`,
  // Never let the tab bar widen the page; overflowing tabs scroll inside the bar
  overflow: "hidden",
}));

// Allow the tabs to shrink inside the flex container so the scrollable variant kicks in
const TabsWrapper = styled("div")({
  flex: 1,
  minWidth: 0,
});

const TabContentContainer = styled(Container)(({ theme }) => ({
  padding: theme.spacing(2),
  textAlign: "left",
}));

const DialogText = styled("span")({
  textAlign: "center",
  margin: "0 auto",
  display: "block",
});

const StyledTab = styled(Tab)(({ theme }) => ({
  paddingLeft: theme.spacing(2),
  paddingRight: theme.spacing(2),
  // Size to the label (e.g. "Registrations • 12") instead of a fixed width that cuts it off
  minWidth: 145,
  maxWidth: "none",
  whiteSpace: "nowrap",
  [theme.breakpoints.down("md")]: {
    minWidth: 0,
    paddingLeft: theme.spacing(1.5),
    paddingRight: theme.spacing(1.5),
  },
  "&.Mui-selected": {
    color: theme.palette.background.default_contrastText,
  },
}));

const StyledTabs = styled(Tabs)(({ theme }) => ({
  "& .MuiTabs-indicator": {
    backgroundColor: theme.palette.background.default_contrastText,
  },
}));

const ProjectInteractionButtonContainer = styled(Container)({
  position: "relative",
});

const ActionButtonsGroup = styled("div")(({ theme }) => ({
  display: "flex",
  alignItems: "center",
  gap: theme.spacing(1),
  paddingRight: theme.spacing(2),
}));

export default function ProjectPageRoot({
  project,
  setMessage,
  isUserFollowing,
  isUserLiking,
  setCurComments,
  followingChangePending,
  likingChangePending,
  projectAdmin,
  numberOfLikes,
  numberOfFollowers,
  handleLike,
  handleFollow,
  similarProjects,
  showSimilarProjects,
  handleHideContent,
  requestedToJoinProject,
  handleJoinRequest,
  hubSupporters,
  hubPage,
  siblingProjects,
  isWasseraktionswochenEnabled,
  isRegistered,
  hasAttended,
  adminCancelled,
  onMembersRefreshed,
}) {
  const cookies = new Cookies();
  const token = cookies.get("auth_token");
  const tabContentRef = useRef(null);
  const tabContentContainerSpaceToRight = ElementSpaceToRight({ el: tabContentRef.current });
  const { locale, user, ReactGA } = useContext(UserContext);
  const texts = getTexts({
    locale: locale,
    page: "project",
    project: project,
    creator: projectAdmin,
  });

  const screenSize = {
    belowTiny: useMediaQuery<Theme>((theme) => theme.breakpoints.down("sm")),
    belowSmall: useMediaQuery<Theme>((theme) => theme.breakpoints.down("md")),
    belowMedium: useMediaQuery<Theme>(
      showSimilarProjects ? "(max-width:1360px)" : "(max-width:1100px)"
    ),
    // need refactor to change the names. this one should be 'belowLarge'
    betweenTinyAndLarg: useMediaQuery<Theme>((theme) => theme.breakpoints.down("lg")),
    // And 'belowLarge' should be 'belowXLarge'
    belowLarge: useMediaQuery<Theme>((theme) => theme.breakpoints.down("xl")),
  };

  const [hash, setHash] = useState(null);
  const [confirmDialogOpen, setConfirmDialogOpen] = useState({
    follow: false,
    leave: false,
    like: false,
  });

  // Lifted state so edits from either the side button or the tab stay in sync
  const [currentEventRegistration, setCurrentEventRegistration] = useState(
    project.registration_config ?? null
  );

  // Per-user registration state (optimistic update on success)
  const [isUserRegistered, setIsUserRegistered] = useState(isRegistered ?? false);
  const hasUserAttended = hasAttended ?? false;
  const isAdminCancelled = adminCancelled ?? false;

  // Local copy of the user's own registration so the "Modify registration"
  // modal can render immediately after a successful POST without needing a
  // page refresh (the SSR `project.my_event_registration` is null at that
  // point since it was fetched before the user registered).
  const [myEventRegistration, setMyEventRegistration] = useState(
    project.my_event_registration ?? null
  );

  useEffect(() => {
    // Clear registration state when auth context switches to logged out.
    if (!user) {
      setIsUserRegistered(false);
    }
  }, [user]);

  // Get registered event slugs from user profile for sidebar projects
  const registeredEventSlugs = useMemo(() => {
    return new Set(user?.registered_event_slugs || []);
  }, [user?.registered_event_slugs]);

  // Registration modal state
  const [registrationModalOpen, setRegistrationModalOpen] = useState(false);
  const handleRegisterClick = () => {
    trackGA4Event(
      "event_registration_modal_opened",
      {
        user_type: user ? "authenticated" : "guest",
        event_slug: project.url_slug,
        has_available_seats: (currentEventRegistration?.available_seats ?? 0) > 0,
      },
      ReactGA
    );
    setRegistrationModalOpen(true);
  };

  // Cancel registration modal state
  const [modifyRegistrationModalOpen, setModifyRegistrationModalOpen] = useState(false);
  const [cancelRegistrationModalOpen, setCancelRegistrationModalOpen] = useState(false);
  const openModifyRegistrationModal = () => {
    setModifyRegistrationModalOpen(true);
  };
  const handleCancelRegistrationSuccess = () => {
    // Cancelling frees every seat of the registration.
    const freedSeats = myEventRegistration?.number_of_seats ?? 1;
    setIsUserRegistered(false);
    setModifyRegistrationModalOpen(false);
    setCancelRegistrationModalOpen(false);
    setMyEventRegistration(null);
    setCurrentEventRegistration((prev) =>
      prev && prev.available_seats != null
        ? { ...prev, available_seats: prev.available_seats + freedSeats }
        : prev
    );
  };
  const handleRegistrationSuccess = (numberOfSeats: number) => {
    setIsUserRegistered(true);
    setCurrentEventRegistration((prev) =>
      prev && prev.available_seats != null
        ? { ...prev, available_seats: Math.max(0, prev.available_seats - numberOfSeats) }
        : prev
    );
  };

  // After a successful registration, refetch the project detail so we get the
  // up-to-date `my_event_registration` (which was null in SSR because the user
  // had not registered yet). This lets the "Modify registration" modal open
  // immediately without requiring a page refresh.
  useEffect(() => {
    if (!isUserRegistered || !token || myEventRegistration) return;
    let cancelled = false;
    (async () => {
      try {
        const resp = await apiRequest({
          method: "get",
          url: `/api/projects/${project.url_slug}/`,
          token: token,
          locale: locale,
        });
        if (!cancelled && resp?.data?.my_event_registration) {
          setMyEventRegistration(resp.data.my_event_registration);
        }
      } catch (err) {
        console.log(err);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [isUserRegistered, token, project.url_slug, locale, myEventRegistration]);
  // Determine whether to show the Registrations tab:
  // only for event admins when registration_config exists
  const user_permission =
    user && project.team && project.team.find((m) => m.id === user.id)
      ? project.team.find((m) => m.id === user.id).permission
      : null;
  const hasAdminPermissions =
    user_permission && [ROLE_TYPES.all_type, ROLE_TYPES.read_write_type].includes(user_permission);

  const showRegistrationsTab =
    project.project_type?.type_id === "event" &&
    currentEventRegistration != null &&
    hasAdminPermissions;

  const typesByTabValue = showRegistrationsTab
    ? ["project", "registrations", "team", "comments"]
    : ["project", "team", "comments"];

  // ref used within:
  // -> ProjectInteractionBoard
  // -> ProjectOverview -> ContactCreatorButton
  const contactProjectCreatorButtonRef = useRef(null);

  // ref used within: ProjectContent > DiscussionPreview
  const projectTabsRef = useRef(null);

  const messageButtonIsVisible = ElementOnScreen({ el: contactProjectCreatorButtonRef.current });

  const creator = project.team?.filter((m) => m.permission === ROLE_TYPES.all_type)[0];

  const [chatDrawerOpen, setChatDrawerOpen] = useState(false);

  const handleClickContact = (event) => {
    event.preventDefault();
    if (!user) {
      return redirect("/signin", {
        redirect: getContactChatRedirectUrl(locale),
        errorMessage: texts.please_create_an_account_or_log_in_to_contact_a_projects_organizer,
      });
    }
    setChatDrawerOpen(true);
  };

  const handleChatDrawerClose = () => {
    setChatDrawerOpen(false);
    const url = new URL(window.location.href);
    if (url.searchParams.has("openContactChat")) {
      url.searchParams.delete("openContactChat");
      replaceUrlKeepingRouterState(url.toString());
    }
  };

  const { isLoading } = useContext(UserContext);
  const [autoOpenHandled, setAutoOpenHandled] = useState(false);
  useEffect(() => {
    if (isLoading || autoOpenHandled) return;
    const params = getParams(window.location.href);
    if (params.openContactChat !== "true") return;
    setAutoOpenHandled(true);
    if (user) {
      setChatDrawerOpen(true);
    } else {
      redirect("/signin", {
        redirect: getRedirectUrl(locale),
        errorMessage: texts.please_create_an_account_or_log_in_to_contact_a_projects_organizer,
      });
    }
  }, [isLoading, user, autoOpenHandled]);
  const { notifications, setNotificationsRead, refreshNotifications } = useContext(UserContext);

  useEffect(() => {
    if (window.location.hash) {
      const hashValue = window.location.hash.replace("#", "");
      const tabIndex = typesByTabValue.indexOf(hashValue);
      if (tabIndex !== -1) {
        setHash(hashValue);
        setTabValue(tabIndex);
      }
    }
  });

  // Handle deep-link for event registration
  useEffect(() => {
    const params = getParams(window.location.href);
    if (params.openRegistration === "true" && project.registration_config) {
      setRegistrationModalOpen(true);
    }
  }, [project.registration_config]);

  /**
   * Calls backend, sending a request to join this project based
   * on user token stored in cookies.
   */
  const handleSendProjectJoinRequest = async (message?: string): Promise<boolean> => {
    if (!user) {
      showFeedbackMessage({
        message: <span>{texts.please_log_in_to_join_a_project}</span>,
        error: true,
        promptLogIn: true,
      });
      return false;
    }
    const token = cookies.get("auth_token");

    try {
      await apiRequest({
        method: "post",
        url: `/api/projects/${project.url_slug}/request_membership/${user.url_slug}/`,
        payload: {
          // Without a message (legacy flow, toggle off) an empty message is sent
          message: message ?? "",
          // TODO: currently, we default user's availability to 4. In
          // the future, we could consider customizing this option
          user_availability: "4",
        },

        headers: {
          Authorization: `Token ${token}`,
        },
      });
      showFeedbackMessage({
        message: texts.your_request_has_been_sent,
        success: true,
      });
      handleJoinRequest(true);
      return true;
    } catch (error) {
      if (!error?.response) console.error(error);
      showFeedbackMessage({
        message: error?.response?.data?.message ?? texts.something_went_wrong,
        error: true,
      });
      if (error?.response?.data?.message === "Request already exists to join project") {
        handleJoinRequest(true);
        return true;
      }
      return false;
    }
  };

  const [tabValue, setTabValue] = useState(hash ? typesByTabValue.indexOf(hash) : 0);

  // pagination will only return 12 members
  const teamTabLabel = () => {
    let teamLabel = texts.team;
    const maxNumberTeamMembers = 12;
    if (project && project.team) {
      if (project.team.length >= maxNumberTeamMembers) {
        teamLabel += ` • ${maxNumberTeamMembers}+`;
      } else if (project.team.length < maxNumberTeamMembers && project.team.length > 0) {
        teamLabel += ` • ${project.team.length}`;
      }
    }
    return teamLabel;
  };

  const registrationsTabLabel = () => {
    let registrationsLabel = texts.registrations;
    if (
      currentEventRegistration?.max_participants != null &&
      currentEventRegistration?.available_seats != null
    ) {
      const takenSeats =
        currentEventRegistration.max_participants - currentEventRegistration.available_seats;
      registrationsLabel += ` • ${takenSeats}`;
    }
    return registrationsLabel;
  };

  // pagination will only return 10 comments
  const discussionTabLabel = () => {
    let discussionLabel = texts.discussion;
    const maxNumberComments = 10;
    const numberOfParentComments = project.comments.length;
    const numberOfReplies = project.comments.reduce((total, p) => total + p?.replies?.length, 0);
    const numberOfComments = numberOfParentComments + numberOfReplies;
    if (project && project.comments) {
      if (project.comments.length >= maxNumberComments) {
        discussionLabel += ` • ${maxNumberComments}+`;
      } else if (project?.team?.length < maxNumberComments && numberOfComments > 0) {
        discussionLabel += ` • ${numberOfComments}`;
      }
    }
    return discussionLabel;
  };

  const handleTabChange = (event, newValue) => {
    if (newValue === 0) window.location.hash = "";
    else window.location.hash = typesByTabValue[newValue];
    setTabValue(newValue);
  };

  const onFollowDialogClose = (confirmed) => {
    if (confirmed) toggleFollowProject();
    setConfirmDialogOpen({ ...confirmDialogOpen, follow: false });
  };

  const onLikeDialogClose = (confirmed) => {
    if (confirmed) toggleLikeProject();
    setConfirmDialogOpen({ ...confirmDialogOpen, like: false });
  };

  const leaveProject = async () => {
    try {
      const resp = await apiRequest({
        method: "post",
        url: "/api/projects/" + project.url_slug + "/leave/",
        payload: {},
        token: token,
        locale: locale,
      });
      console.log(resp);
      if (resp.status === 200)
        setMessage({
          message: <span>{texts.you_have_successfully_left_the_project}</span>,
          messageType: "success",
        });
      // Reload the members ourselves: with only the hash differing from the current URL,
      // Next treats the redirect as a hash change and skips the server-side reload.
      if (resp.status === 200 && onMembersRefreshed) await onMembersRefreshed();
      // Stay on the tab the user left from (description or team).
      const tabHash = window.location.hash.replace("#", "") || undefined;
      redirect(
        `/projects/${project.url_slug}`,
        { message: texts.you_have_successfully_left_the_project },
        tabHash
      );
    } catch (e) {
      console.log(e?.response?.data?.message);
      setMessage({
        message: <span>{e?.response?.data?.message}</span>,
        messageType: "error",
      });
    }
  };

  const onConfirmDialogClose = async (confirmed) => {
    if (confirmed) await leaveProject();
    setConfirmDialogOpen({ ...confirmDialogOpen, leave: false });
  };

  const { showFeedbackMessage } = useContext(FeedbackContext);

  const handleToggleFollowProject = () => {
    if (!token)
      showFeedbackMessage({
        message: <span>{texts.please_log_in_to_follow_a_project}</span>,
        error: true,
        promptLogIn: true,
      });
    else if (isUserFollowing) setConfirmDialogOpen({ ...confirmDialogOpen, follow: true });
    else toggleFollowProject();
  };

  const toggleFollowProject = () => {
    handleFollow(isUserFollowing, false, true);
    apiRequest({
      method: "post",
      url: "/api/projects/" + project.url_slug + "/set_follow/",
      payload: { following: !isUserFollowing },
      token: token,
      locale: locale,
    })
      .then(function (response) {
        handleFollow(response.data.following, true, false);
        updateFollowers();
        showFeedbackMessage({
          message: response.data.message,
        });
      })
      .catch(function (error) {
        console.log(error);
        if (error && error.reponse) console.log(error.response);
      });
  };

  const handleToggleLikeProject = () => {
    if (!token)
      showFeedbackMessage({
        message: <span>{texts.please_log_in_to_like_a_project}</span>,
        error: true,
        promptLogIn: true,
      });
    else if (isUserLiking) setConfirmDialogOpen({ ...confirmDialogOpen, like: true });
    else toggleLikeProject();
  };

  const toggleLikeProject = () => {
    handleLike(isUserLiking, false, true);
    apiRequest({
      method: "post",
      url: "/api/projects/" + project.url_slug + "/set_like/",
      payload: { liking: !isUserLiking },
      token: token,
      locale: locale,
    })
      .then(function (response) {
        handleLike(response.data.liking, true, false);
        updateLikes();
        showFeedbackMessage({
          message: response.data.message,
        });
      })
      .catch(function (error) {
        console.log(error);
        if (error && error.reponse) console.log(error.response);
      });
  };

  const requestLeaveProject = () => {
    const user_permission =
      user && project.team && project.team.find((m) => m.id === user.id)
        ? project.team.find((m) => m.id === user.id).permission
        : null;
    const team_size = project?.team?.length;
    if (user_permission === ROLE_TYPES.all_type && team_size > 1)
      setMessage({
        message: `You can't leave a project as the creator. Please give the creator role to another team member by clicking "Manage Members" in the team tab.`,
        messageType: "error",
      });
    else setConfirmDialogOpen({ ...confirmDialogOpen, leave: true });
  };

  const handleReadNotifications = async (notificationType) => {
    if (!notifications || notifications.length === 0) return;
    const notification_to_set_read = notifications.filter(
      (n) => n.notification_type === notificationType && n.project.url_slug === project.url_slug
    );
    await setNotificationsRead(token, notification_to_set_read, locale);
    await refreshNotifications();
  };

  const [initiallyCaughtFollowers, setInitiallyCaughtFollowers] = useState(false);
  const [followers, setFollowers] = useState([]);
  const [showFollowers, setShowFollowers] = useState(false);
  const toggleShowFollowers = async () => {
    setShowFollowers(!showFollowers);
    if (!initiallyCaughtFollowers) {
      await updateFollowers();
      handleReadNotifications(NOTIFICATION_TYPES.indexOf("project_follower"));
      setInitiallyCaughtFollowers(true);
    }
  };
  const updateFollowers = async () => {
    const retrievedFollowers = await getFollowers(project, token, locale);
    setFollowers(retrievedFollowers);
  };
  const [initiallyCaughtLikes, setInitiallyCaughtLikes] = useState(false);
  const [likes, setLikes] = useState([]);
  const [showLikes, setShowLikes] = useState(false);
  const toggleShowLikes = async () => {
    setShowLikes(!showLikes);
    if (!initiallyCaughtLikes) {
      await updateLikes();
      handleReadNotifications(NOTIFICATION_TYPES.indexOf("project_like"));
      setInitiallyCaughtLikes(true);
    }
  };
  const updateLikes = async () => {
    const retrievedLikes = await getLikes(project, token, locale);
    setLikes(retrievedLikes);
  };

  const { isEnabled, isLoading: featureTogglesLoading } = useFeatureToggles();
  const joinRequestsEnabled = isEnabled("PROJECT_JOIN_REQUEST_CONFIRMATION", false);

  const [showRequesters, setShowRequesters] = useState(false);
  const toggleShowRequests = () => {
    if (joinRequestsEnabled) {
      // The open requests are listed on the team tab; the legacy modal isn't used.
      // Their notifications stay unread until the admin opens the request itself.
      handleTabChange(null, typesByTabValue.indexOf("team"));
      projectTabsRef.current?.scrollIntoView?.();
    } else {
      setShowRequesters(!showRequesters);
      handleReadNotifications(NOTIFICATION_TYPES.indexOf("join_project_request"));
    }
  };

  const [gotParams, setGotParams] = useState(false);
  useEffect(() => {
    if (!gotParams) {
      const params = getParams(window.location.href);
      if (params.show_followers && !showFollowers) toggleShowFollowers();
      if (params.show_likes && !showLikes) toggleShowLikes();
      setGotParams(true);
    }
  });

  // Links in join request emails and notifications use ?show_join_requests=true.
  // Wait for the feature toggles, since they decide between the team tab and the legacy modal.
  const [gotJoinRequestsParam, setGotJoinRequestsParam] = useState(false);
  useEffect(() => {
    if (featureTogglesLoading || gotJoinRequestsParam) return;
    setGotJoinRequestsParam(true);
    if (getParams(window.location.href).show_join_requests && !showRequesters) {
      toggleShowRequests();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [featureTogglesLoading, gotJoinRequestsParam]);
  const bindLike = useLongPress(() => {
    toggleShowLikes();
  });
  const bindFollow = useLongPress(() => {
    toggleShowFollowers();
  });

  const latestParentComment = [project.comments[0]];

  const handleRegistrationModalClose = () => {
    setRegistrationModalOpen(false);
    // Remove the openRegistration query param from the URL when closing the modal
    const url = new URL(window.location.href);
    url.searchParams.delete("openRegistration");
    replaceUrlKeepingRouterState(url.toString());
  };

  return (
    <Root>
      <ProjectOverview
        contactProjectCreatorButtonRef={contactProjectCreatorButtonRef}
        followers={followers}
        followingChangePending={followingChangePending}
        handleClickContact={handleClickContact}
        handleToggleFollowProject={handleToggleFollowProject}
        handleToggleLikeProject={handleToggleLikeProject}
        hasAdminPermissions={hasAdminPermissions}
        initiallyCaughtFollowers={initiallyCaughtFollowers}
        initiallyCaughtLikes={initiallyCaughtLikes}
        isUserFollowing={isUserFollowing}
        isUserLiking={isUserLiking}
        likes={likes}
        likingChangePending={likingChangePending}
        numberOfFollowers={numberOfFollowers}
        numberOfLikes={numberOfLikes}
        project={project}
        projectAdmin={projectAdmin}
        screenSize={screenSize}
        showFollowers={showFollowers}
        showLikes={showLikes}
        toggleShowFollowers={toggleShowFollowers}
        toggleShowLikes={toggleShowLikes}
        hubUrl={hubPage}
        isWasseraktionswochenEnabled={isWasseraktionswochenEnabled}
        handleRegisterClick={handleRegisterClick}
        isUserRegistered={isUserRegistered}
        hasAttended={hasUserAttended}
        adminCancelled={isAdminCancelled}
        onModifyRegistrationClick={openModifyRegistrationModal}
        eventRegistration={currentEventRegistration}
      />

      <TabsContainerWithoutPadding disableGutters>
        <TabsWrapper ref={projectTabsRef}>
          <StyledTabs
            variant={screenSize.belowSmall ? "scrollable" : "standard"}
            scrollButtons={screenSize.belowSmall ? "auto" : false}
            allowScrollButtonsMobile
            value={tabValue}
            onChange={handleTabChange}
          >
            <StyledTab label={texts.project} />
            {showRegistrationsTab && <StyledTab label={registrationsTabLabel()} />}
            <StyledTab label={teamTabLabel()} />
            <StyledTab label={discussionTabLabel()} />
          </StyledTabs>
        </TabsWrapper>

        {!screenSize.belowSmall && (
          <ActionButtonsGroup>
            <ProjectAddToCalendarButton project={project} isUserRegistered={isUserRegistered} />
            <ProjectSocialMediaShareButton
              project={project}
              projectAdmin={projectAdmin}
              hubUrl={hubPage}
            />
          </ActionButtonsGroup>
        )}
      </TabsContainerWithoutPadding>
      <ProjectInteractionButtonContainer>
        <ProjectInteractionButtons
          screenSize={screenSize}
          project={project}
          projectAdmin={projectAdmin}
          handleClickContact={handleClickContact}
          hasAdminPermissions={hasAdminPermissions}
          texts={texts}
          isUserFollowing={isUserFollowing}
          isUserLiking={isUserLiking}
          handleToggleFollowProject={handleToggleFollowProject}
          handleToggleLikeProject={handleToggleLikeProject}
          toggleShowFollowers={toggleShowFollowers}
          followingChangePending={followingChangePending}
          likingChangePending={likingChangePending}
          messageButtonIsVisible={messageButtonIsVisible}
          contactProjectCreatorButtonRef={contactProjectCreatorButtonRef}
          tabContentContainerSpaceToRight={tabContentContainerSpaceToRight}
          numberOfFollowers={numberOfFollowers}
          numberOfLikes={numberOfLikes}
          bindLike={bindLike}
          bindFollow={bindFollow}
          user={user}
          handleRegisterClick={handleRegisterClick}
          isUserRegistered={isUserRegistered}
          hasAttended={hasUserAttended}
          adminCancelled={isAdminCancelled}
          onModifyRegistrationClick={openModifyRegistrationModal}
          eventRegistration={currentEventRegistration}
        />
      </ProjectInteractionButtonContainer>

      <TabContentContainer disableGutters ref={tabContentRef}>
        <TabContent value={tabValue} index={0}>
          <ProjectContent
            project={project}
            leaveProject={requestLeaveProject}
            discussionTabLabel={discussionTabLabel()}
            latestParentComment={latestParentComment}
            handleTabChange={handleTabChange}
            typesByTabValue={typesByTabValue}
            projectTabsRef={projectTabsRef}
            showRequesters={showRequesters}
            toggleShowRequests={toggleShowRequests}
            handleSendProjectJoinRequest={handleSendProjectJoinRequest}
            requestedToJoinProject={requestedToJoinProject}
            hubUrl={hubPage}
            eventRegistration={currentEventRegistration}
            onEventRegistrationUpdated={setCurrentEventRegistration}
            onMembersRefreshed={onMembersRefreshed}
          />
        </TabContent>
        {showRegistrationsTab && (
          <TabContent value={tabValue} index={1}>
            <ProjectRegistrationsContent
              project={project}
              eventRegistration={currentEventRegistration}
              onEventRegistrationUpdated={setCurrentEventRegistration}
            />
          </TabContent>
        )}
        <TabContent value={tabValue} index={showRegistrationsTab ? 2 : 1}>
          <ProjectTeamContent
            project={project}
            onMembersRefreshed={onMembersRefreshed}
            handleSendProjectJoinRequest={handleSendProjectJoinRequest}
            requestedToJoinProject={requestedToJoinProject}
            leaveProject={requestLeaveProject}
          />
        </TabContent>

        <TabContent value={tabValue} index={showRegistrationsTab ? 3 : 2}>
          <ProjectCommentsContent
            project={project}
            user={user}
            token={token}
            setCurComments={setCurComments}
            hubUrl={hubPage}
          />
        </TabContent>
        {screenSize.betweenTinyAndLarg && (
          <>
            <ProjectSideBar
              showSimilarProjects={showSimilarProjects}
              isSmallScreen
              texts={texts}
              handleHideContent={handleHideContent}
              similarProjects={similarProjects}
              locale={locale}
              hubSupporters={hubSupporters}
              hubName={hubPage}
              siblingProjects={siblingProjects}
              isWasseraktionswochenEnabled={isWasseraktionswochenEnabled}
              registeredEventSlugs={registeredEventSlugs}
              hubUrl={hubPage}
            />
          </>
        )}
      </TabContentContainer>

      <ConfirmDialog
        open={confirmDialogOpen.follow}
        onClose={onFollowDialogClose}
        title={texts.do_you_really_want_to_unfollow}
        text={<DialogText>{texts.are_you_sure_that_you_want_to_unfollow_this_project}</DialogText>}
        confirmText={texts.yes}
        cancelText={texts.no}
      />
      <ConfirmDialog
        open={confirmDialogOpen.like}
        onClose={onLikeDialogClose}
        title={texts.do_you_really_want_to_dislike}
        text={<DialogText>{texts.are_you_sure_that_you_want_to_dislike_this_project}</DialogText>}
        confirmText={texts.yes}
        cancelText={texts.no}
      />
      <ConfirmDialog
        open={confirmDialogOpen.leave}
        onClose={onConfirmDialogClose}
        title={texts.do_you_really_want_to_leave_this_project}
        text={
          <DialogText>
            {texts.are_you_sure_that_you_want_to_leave_this_project}
            <br />
            {texts.you_wont_be_part_of_the_team_anymore}
            {project?.team?.length === 1 && (
              <Typography color="error">
                <b>{texts.you_are_the_only_member_of_this_project}</b>
              </Typography>
            )}
          </DialogText>
        }
        confirmText={texts.yes}
        cancelText={texts.no}
      />
      {project.registration_config && !project.registration_config.is_draft && (
        <EventRegistrationModal
          open={registrationModalOpen}
          onClose={() => handleRegistrationModalClose()}
          project={project}
          onRegistrationSuccess={handleRegistrationSuccess}
        />
      )}
      {project.registration_config && !project.registration_config.is_draft && (
        <ViewRegistrationAnswersModal
          open={modifyRegistrationModalOpen}
          onClose={() => setModifyRegistrationModalOpen(false)}
          registration={myEventRegistration}
          title={texts.registration_answers_modal_title_self as string}
          fields={currentEventRegistration?.fields ?? []}
          maxSeatsPerRegistration={currentEventRegistration?.max_seats_per_registration}
          event={{
            name: project.name,
            start_date: project.start_date,
            end_date: project.end_date,
          }}
          cancelAction={{ onCancelClick: () => setCancelRegistrationModalOpen(true) }}
        />
      )}
      {project.registration_config && !project.registration_config.is_draft && (
        <CancelRegistrationModal
          open={cancelRegistrationModalOpen}
          onClose={() => setCancelRegistrationModalOpen(false)}
          project={project}
          onCancellationSuccess={handleCancelRegistrationSuccess}
        />
      )}
      {creator && (
        <ChatDrawer
          open={chatDrawerOpen}
          onClose={handleChatDrawerClose}
          contactPerson={creator}
          contextTerm={texts.contact_chat_context_term}
          contactRole={texts.contact_person}
          origin={{ type: "project", urlSlug: project.url_slug, id: project.id }}
        />
      )}
    </Root>
  );
}

function TabContent({ value, index, children }) {
  return <div hidden={value !== index}>{children}</div>;
}

// Carries the "open the contact chat after login" intent through the sign-in
// round-trip. The query parameter must be inserted before any hash (the page
// keeps its active tab in the URL hash).
const getContactChatRedirectUrl = (locale: string) => {
  const url = getRedirectUrl(locale);
  const [pathAndQuery, hash] = url.split("#");
  if (pathAndQuery.includes("openContactChat=")) return url;
  const separator = pathAndQuery.includes("?") ? "&" : "?";
  return `${pathAndQuery}${separator}openContactChat=true${hash ? "#" + hash : ""}`;
};

const getFollowers = async (project, token, locale) => {
  try {
    const resp = await apiRequest({
      method: "get",
      url: "/api/projects/" + project.url_slug + "/followers/",
      token: token,
      locale: locale,
    });
    return resp.data.results;
  } catch (err) {
    console.log(err);
    if (err.response && err.response.data) console.log("Error: " + err.response.data.detail);
  }
};

const getLikes = async (project, token, locale) => {
  try {
    const resp = await apiRequest({
      method: "get",
      url: "/api/projects/" + project.url_slug + "/likes/",
      token: token,
      locale: locale,
    });
    return resp.data.results;
  } catch (err) {
    console.log(err);
    if (err.response && err.response.data) console.log("Error: " + err.response.data.detail);
  }
};
