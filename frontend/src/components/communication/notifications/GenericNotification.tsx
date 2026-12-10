import {
  Avatar,
  IconButton,
  Link,
  ListItemAvatar,
  ListItemIcon,
  ListItemText,
  Theme,
} from "@mui/material";
import { styled, SxProps } from "@mui/material/styles";
import React, { useContext } from "react";
import { getLocalePrefix } from "../../../../public/lib/apiOperations";
import { getImageUrl } from "../../../../public/lib/imageOperations";
import UserContext from "../../context/UserContext";
import { StyledMenuItem } from "./Notification";
import CloseIcon from "@mui/icons-material/Close";
import Cookies from "universal-cookie";
import { navigateTo } from "../../../utils/navigateTo";

const Content = styled("div")({
  display: "flex",
  alignItems: "center",
});

const messageSenderSx: SxProps<Theme> = (theme) => ({
  fontWeight: 600,
  width: "90%",
  whiteSpace: "normal",
  overflow: "hidden",
  WebkitBoxOrient: "vertical",
  display: "-webkit-box",
  wordBreak: "break-word",
  color: theme.palette.background.default_contrastText,
});

const notificationTextSx: SxProps<Theme> = {
  width: "90%",
  whiteSpace: "normal",
  overflow: "hidden",
  WebkitBoxOrient: "vertical",
  display: "-webkit-box",
  WebkitLineClamp: 1,
  wordBreak: "break-word",
};

type Props = {
  link: any;
  primaryText: any;
  secondaryText?: any;
  notificationIcon?: any;
  avatar?: any;
  notification: any;
  /** Mark this notification read when it is clicked, before following the link. */
  markReadOnClick?: boolean;
};

// Upper limit for waiting on the read call before navigating anyway.
const MARK_READ_TIMEOUT_MS = 2000;

export default function GenericNotification({
  link,
  primaryText,
  secondaryText,
  notificationIcon,
  avatar,
  notification,
  markReadOnClick = false,
}: Props) {
  const token = new Cookies().get("auth_token");
  const { locale, setNotificationsRead, refreshNotifications, hideNotification } = useContext(
    UserContext
  );

  const deleteNotification = async () => {
    hideNotification(notification.id);
    await setNotificationsRead(token, [notification], locale);
    await refreshNotifications();
  };

  const href = getLocalePrefix(locale) + link;

  const markRead = () =>
    Promise.race([
      setNotificationsRead(token, [notification], locale),
      new Promise((resolve) => setTimeout(resolve, MARK_READ_TIMEOUT_MS)),
    ]).catch(() => undefined);

  const handleClick = async (event: React.MouseEvent) => {
    if (!markReadOnClick) return;
    // Opening in a new tab keeps this page, so the read call can't get lost.
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) {
      void markRead();
      return;
    }
    event.preventDefault();
    hideNotification(notification.id);
    // Wait for the read call so leaving the page doesn't cancel it.
    await markRead();
    navigateTo(href);
  };

  const handleAuxClick = (event: React.MouseEvent) => {
    // Middle click opens a new tab without firing onClick.
    if (markReadOnClick && event.button === 1) void markRead();
  };

  return (
    <StyledMenuItem>
      <Link href={href} underline="none" onClick={handleClick} onAuxClick={handleAuxClick}>
        <Content>
          {avatar ? (
            <ListItemAvatar>
              <Avatar alt={avatar.alt} src={getImageUrl(avatar.image)} />
            </ListItemAvatar>
          ) : (
            <ListItemIcon>
              <notificationIcon.icon />
            </ListItemIcon>
          )}
          <ListItemText
            primary={primaryText}
            secondary={secondaryText}
            primaryTypographyProps={{
              sx: messageSenderSx,
            }}
            secondaryTypographyProps={{
              sx: notificationTextSx,
            }}
          />
        </Content>
      </Link>
      <IconButton onClick={deleteNotification} sx={{ position: "absolute", right: 0 }} size="large">
        <CloseIcon />
      </IconButton>
    </StyledMenuItem>
  );
}
