import { Button, Typography } from "@mui/material";
import { styled } from "@mui/material/styles";
import AccountBoxIcon from "@mui/icons-material/AccountBox";
import LocationOnIcon from "@mui/icons-material/LocationOn";
import { useRouter } from "next/router";
import React, { useCallback, useContext, useEffect, useRef, useState } from "react";
import Cookies from "universal-cookie";

import ROLE_TYPES from "../../../public/data/role_types";
import { appHref } from "../../../public/lib/appLink";
import { HubContext } from "../context/HubContext";
import getTexts from "../../../public/texts/texts";
import { NOTIFICATION_TYPES } from "../communication/notifications/Notification";
import UserContext from "../context/UserContext";
import LoginNudge from "../general/LoginNudge";
import ProfilePreviews from "./../profile/ProfilePreviews";
import { useFeatureToggles } from "../featureToggle";
import { JOIN_REQUESTS_CHANGED_EVENT } from "../../../public/lib/joinRequestOperations";
import { getMembershipRequests } from "../../../public/lib/projectOperations";
import JoinRequestDetailDialog from "./JoinRequestDetailDialog";
import OpenJoinRequestsList, { OpenJoinRequest } from "./OpenJoinRequestsList";
import OwnJoinRequest from "./OwnJoinRequest";
import JoinButton, { showJoinButton } from "./Buttons/JoinButton";
import { replaceUrlKeepingRouterState } from "../../utils/replaceUrl";

const EditButton = styled(Button)(({ theme }) => ({
  float: "right",
  marginBottom: theme.spacing(1),
}));

const LeaveButton = styled(Button)(({ theme }) => ({
  float: "right",
  marginBottom: theme.spacing(1),
  marginLeft: theme.spacing(1),
  background: theme.palette.error.main,
  color: "white",
  "&:hover": {
    backgroundColor: theme.palette.error.main,
  },
}));

const StyledJoinButton = styled(JoinButton)(({ theme }) => ({
  float: "right",
  marginBottom: theme.spacing(1),
}));

function getTeamWithAdditionalInfo(team, texts) {
  return team.map((m) => {
    const additionalInfo = [];
    if (m.location) {
      additionalInfo.push({
        text: m.location,
        importance: "high",
        icon: LocationOnIcon,
        iconName: "LocationOnIcon",
        toolTipText: texts.location,
      });
    }

    if (m.role) {
      additionalInfo.push({
        text: m.role,
        importance: "high",
        icon: AccountBoxIcon,
        iconName: "AccountBoxIcon",
        toolTipText: texts.role_in_project,
      });
    }

    if (m.availability && m.availability !== "not_specified") {
      additionalInfo.push({
        text: m.availability.name,
        importance: "low",
      });
    }

    return { ...m, additionalInfo: additionalInfo };
  });
}

export default function TeamContent({
  project,
  onMembersRefreshed,
  handleSendProjectJoinRequest,
  requestedToJoinProject,
  openJoinRequestId,
  onJoinRequestWithdrawn,
  leaveProject,
}: any) {
  const { user, locale, notifications, setNotificationsRead, refreshNotifications } = useContext(
    UserContext
  );
  const { hubUrl } = useContext(HubContext);
  const texts = getTexts({ page: "project", locale: locale });
  const router = useRouter();
  const { isEnabled } = useFeatureToggles();
  const joinRequestsEnabled = isEnabled("PROJECT_JOIN_REQUEST_CONFIRMATION", false);
  const token = new Cookies().get("auth_token");

  const isAdmin =
    !!user &&
    !!project.team &&
    [ROLE_TYPES.all_type, ROLE_TYPES.read_write_type].includes(
      project.team.find((m) => m.id === user.id)?.permission
    );

  const [openRequests, setOpenRequests] = useState<OpenJoinRequest[]>([]);
  const [selectedRequestId, setSelectedRequestId] = useState<string | number | null>(null);

  const loadOpenRequests = useCallback(async () => {
    try {
      setOpenRequests(await getMembershipRequests(project.url_slug, locale, token));
    } catch (e) {
      console.log(e);
    }
  }, [project.url_slug, locale, token]);

  useEffect(() => {
    if (joinRequestsEnabled && isAdmin) void loadOpenRequests();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joinRequestsEnabled, isAdmin]);

  // Deep link: open the dialog from ?join_request=<id> (client-side only, after mount)
  const queryJoinRequest = router?.query?.join_request;
  useEffect(() => {
    if (!joinRequestsEnabled) return;
    const id = Array.isArray(queryJoinRequest) ? queryJoinRequest[0] : queryJoinRequest;
    setSelectedRequestId(id ?? null);
  }, [joinRequestsEnabled, queryJoinRequest]);

  // The admin has seen this request, so its "wants to join" notification is done.
  // Runs again when the notifications arrive after the dialog (deep link on page load).
  // Each notification is sent only once, so a failed call can't loop via the refresh.
  const markedReadIds = useRef(new Set<number>());
  useEffect(() => {
    if (!joinRequestsEnabled || selectedRequestId == null || !notifications?.length) return;
    const seen = notifications.filter(
      (n) =>
        n.notification_type === NOTIFICATION_TYPES.indexOf("join_project_request") &&
        String(n.membership_request_id) === String(selectedRequestId) &&
        !markedReadIds.current.has(n.id)
    );
    if (seen.length === 0) return;
    seen.forEach((n) => markedReadIds.current.add(n.id));
    void (async () => {
      await setNotificationsRead(token, seen, locale);
      await refreshNotifications();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [joinRequestsEnabled, selectedRequestId, notifications]);

  // Opening from the list only needs state. The ?join_request param is just the trigger
  // for links; drop it on close so a reload doesn't reopen the dialog. Neither step
  // changes the route, so the page isn't reloaded or re-rendered.
  const closeJoinRequest = () => {
    setSelectedRequestId(null);
    const url = new URL(window.location.href);
    if (!url.searchParams.has("join_request")) return;
    url.searchParams.delete("join_request");
    replaceUrlKeepingRouterState(url.toString());
  };

  const handleDecided = async (action: "approve" | "reject") => {
    await loadOpenRequests();
    // keep the open-requests badge in the side buttons in sync
    window.dispatchEvent(new Event(JOIN_REQUESTS_CHANGED_EVENT));
    // refresh the team members after an approval
    if (action === "approve" && onMembersRefreshed) await onMembersRefreshed();
  };

  const dialog = joinRequestsEnabled ? (
    <JoinRequestDetailDialog
      open={selectedRequestId != null}
      projectUrlSlug={project.url_slug}
      requestId={selectedRequestId}
      onClose={closeJoinRequest}
      onDecided={handleDecided}
    />
  ) : null;

  // After a 409 the request may have been approved, so the team may have changed too.
  const handleOwnRequestWithdrawn = async (alreadyDecided: boolean) => {
    if (onJoinRequestWithdrawn) onJoinRequestWithdrawn();
    if (alreadyDecided && onMembersRefreshed) await onMembersRefreshed();
  };

  const joinButton =
    handleSendProjectJoinRequest && showJoinButton(project, user) ? (
      <StyledJoinButton
        handleSendProjectJoinRequest={handleSendProjectJoinRequest}
        requestedToJoin={requestedToJoinProject}
      />
    ) : null;

  // Not logged in
  if (!user) {
    return (
      <>
        {joinButton}
        <LoginNudge whatToDo={texts.to_see_this_projects_team_members} />
      </>
    );
  }

  // TODO: admin access, review members
  if (project.team) {
    return (
      <>
        {dialog}
        {joinButton}
        {joinRequestsEnabled && isAdmin && (
          <OpenJoinRequestsList requests={openRequests} onSelect={setSelectedRequestId} />
        )}
        {joinRequestsEnabled && requestedToJoinProject && openJoinRequestId != null && (
          <OwnJoinRequest
            projectUrlSlug={project.url_slug}
            requestId={openJoinRequestId}
            onWithdrawn={handleOwnRequestWithdrawn}
          />
        )}
        {user && !!project.team.find((m) => m.id === user.id) && (
          <>
            {leaveProject && (
              <LeaveButton variant="contained" onClick={leaveProject}>
                {texts.leave_project}
              </LeaveButton>
            )}
            {[ROLE_TYPES.all_type, ROLE_TYPES.read_write_type].includes(
              project.team.find((m) => m.id === user.id).permission
            ) && (
              <EditButton
                variant="contained"
                href={appHref("/manageProjectMembers/" + project.url_slug, { hubUrl, locale })}
              >
                {texts.manage_members}
              </EditButton>
            )}
          </>
        )}
        <ProfilePreviews
          profiles={getTeamWithAdditionalInfo(project.team, texts)}
          allowMessage
          showAdditionalInfo={true}
          parentHandlesGridItems={true}
        />
      </>
    );
  }

  return <Typography>{texts.we_could_not_find_any_members_of_this_project}</Typography>;
}
