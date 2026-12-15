import {
  Avatar,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  IconButton,
  List,
  ListItem,
  ListItemAvatar,
  ListItemText,
  Typography,
} from "@mui/material";
import { styled } from "@mui/material/styles";
import CloseIcon from "@mui/icons-material/Close";
import React, { useContext, useState } from "react";
import Cookies from "universal-cookie";

import { getImageUrl } from "../../../public/lib/imageOperations";
import { withdrawJoinRequest } from "../../../public/lib/joinRequestOperations";
import getTexts from "../../../public/texts/texts";
import FeedbackContext from "../context/FeedbackContext";
import UserContext from "../context/UserContext";

const Wrapper = styled("section")(({ theme }) => ({
  marginBottom: theme.spacing(3),
}));

// Dialog title with the close icon on the left, as in EventRegistrationModal
const ConfirmTitle = styled(DialogTitle)({
  display: "flex",
  alignItems: "center",
});

const CloseButton = styled(IconButton)(({ theme }) => ({
  marginLeft: theme.spacing(-1),
  marginRight: theme.spacing(1),
  color: theme.palette.grey[500],
}));

type Props = {
  projectUrlSlug: string;
  requestId: number;
  // Called once the request is no longer pending: withdrawn, or already decided (409).
  // eslint-disable-next-line no-unused-vars
  onWithdrawn: (alreadyDecided: boolean) => void;
};

/** The requester's own open join request on the team tab, with "Withdraw request". */
export default function OwnJoinRequest({ projectUrlSlug, requestId, onWithdrawn }: Props) {
  const { user, locale } = useContext(UserContext);
  const { showFeedbackMessage } = useContext(FeedbackContext);
  const texts = getTexts({ page: "project", locale: locale });
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  if (!user) return null;
  const name = `${user.first_name} ${user.last_name}`;

  const closeConfirm = () => {
    if (!submitting) setConfirmOpen(false);
  };

  // Like JoinRequestDialog: the dialog stays open while sending and after an error,
  // so the user can retry.
  const withdraw = async () => {
    if (submitting) return;
    setSubmitting(true);
    try {
      await withdrawJoinRequest(projectUrlSlug, requestId, locale, new Cookies().get("auth_token"));
      setConfirmOpen(false);
      showFeedbackMessage({ message: texts.own_join_request_withdrawn, success: true });
      onWithdrawn(false);
    } catch (e: any) {
      if (e?.response?.status === 409) {
        setConfirmOpen(false);
        showFeedbackMessage({ message: texts.own_join_request_already_decided, error: true });
        onWithdrawn(true);
      } else {
        showFeedbackMessage({ message: texts.own_join_request_withdraw_error, error: true });
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Wrapper aria-labelledby="own-join-request-title">
      <Typography id="own-join-request-title" variant="h6" component="h2">
        {texts.own_join_request_title}
      </Typography>
      <List>
        {/* Button in the row's flex layout (not secondaryAction), so it can't cover the name */}
        <ListItem>
          <ListItemAvatar>
            <Avatar src={getImageUrl(user.image)} alt={name} />
          </ListItemAvatar>
          <ListItemText primary={name} />
          <Button size="small" onClick={() => setConfirmOpen(true)}>
            {texts.own_join_request_withdraw}
          </Button>
        </ListItem>
      </List>
      <Dialog
        open={confirmOpen}
        onClose={closeConfirm}
        fullWidth
        maxWidth="xs"
        aria-labelledby="withdraw-join-request-title"
      >
        <ConfirmTitle>
          <CloseButton aria-label={texts.close} onClick={closeConfirm} disabled={submitting}>
            <CloseIcon />
          </CloseButton>
          <span id="withdraw-join-request-title">
            {texts.own_join_request_withdraw_confirm_title}
          </span>
        </ConfirmTitle>
        <DialogContent>
          <DialogContentText>{texts.own_join_request_withdraw_confirm_text}</DialogContentText>
        </DialogContent>
        <DialogActions sx={{ px: { xs: 2, sm: 3 }, pb: 2 }}>
          <Button
            variant="contained"
            fullWidth
            sx={{ whiteSpace: "nowrap" }}
            onClick={withdraw}
            disabled={submitting}
            startIcon={submitting ? <CircularProgress size={16} color="inherit" /> : undefined}
          >
            {texts.own_join_request_withdraw_confirm}
          </Button>
        </DialogActions>
      </Dialog>
    </Wrapper>
  );
}
