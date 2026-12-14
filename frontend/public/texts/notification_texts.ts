// Requester texts name the project type; unknown types use the "project" wording.
const getProjectTypeTerms = (project) => {
  const typeId = project?.project_type?.type_id;
  if (typeId === "idea") return { en: "idea", de: "die Idee" };
  if (typeId === "event") return { en: "event", de: "das Event" };
  return { en: "project", de: "das Projekt" };
};

export default function getNotificationTexts({ idea, project, requesterName, deciderName }) {
  const projectTypeTerms = getProjectTypeTerms(project);
  return {
    message_from: {
      en: "Message from",
      de: "Nachricht von",
    },
    message_in: {
      en: "Message in",
      de: "Nachricht in",
    },
    placeholder_notification: {
      en:
        "You're all caught up! Here you will be notified on private messages, interactions with your content and updates from projects you follow.",
      de:
        "Du bist auf dem aktuellsten Stand! Hier wirst du zu privaten Nachrichten, Interaktionen zu deinen Inhalten und Aktualisierungen zu Projekten, denen zu folgst, benachrichtigt.",
    },
    comment_on: {
      en: "Comment on",
      de: "Kommentar zu",
    },
    reply_to_your_comment_on: {
      en: "Reply to your comment on",
      de: "Antwort auf deinen Kommentar zu",
    },
    now_follows_your_project: {
      en: "now follows your project",
      de: "folgt jetzt deinem Projekt",
    },
    liked_your_project: {
      en: `liked your project "${project?.name}"`,
      de: `hat dein Projekt "${project?.name}" geliked`,
    },
    go_to_inbox: {
      en: "Go to Inbox",
      de: "Zum Posteingang",
    },
    joined_your_idea: {
      en: `is now participating in your idea ${idea?.name}`,
      de: `macht jetzt bei der Idee "${idea?.name}" mit`,
    },
    send_a_Message_to_welcome_them_in_the_group_chat: {
      en: "Send a message in the chat to welcome them!",
      de: "Schreibe eine Willkommensnachricht in den Chat!",
    },
    mentioned_you_in_comment_about_project: {
      en: `has mentioned you in a comment`,
      de: `hat dich in einem Kommentar erwähnt`,
    },
    wants_to_join_your_project: {
      en: `wants to join your project "${project?.name}"`,
      de: `möchte bei deinem Project "${project?.name}" mitmachen`,
    },
    project_accepted_you_as_a_member: {
      en: `Your request to join the team of the ${projectTypeTerms.en} "${project?.name}" was accepted.`,
      de: `Deine Mitmachanfrage für ${projectTypeTerms.de} „${project?.name}“ wurde angenommen.`,
    },
    project_declined_your_request: {
      en: `Your request to join the team of the ${projectTypeTerms.en} "${project?.name}" was declined.`,
      de: `Deine Mitmachanfrage für ${projectTypeTerms.de} „${project?.name}“ wurde abgelehnt.`,
    },
    admin_accepted_join_request: {
      en: `${deciderName} accepted ${requesterName}'s request to join "${project?.name}".`,
      de: `${deciderName} hat die Mitmachanfrage von ${requesterName} für „${project?.name}“ angenommen.`,
    },
    admin_declined_join_request: {
      en: `${deciderName} declined ${requesterName}'s request to join "${project?.name}".`,
      de: `${deciderName} hat die Mitmachanfrage von ${requesterName} für „${project?.name}“ abgelehnt.`,
    },
    join_request_was_accepted: {
      en: `${requesterName}'s request to join "${project?.name}" was accepted.`,
      de: `Die Mitmachanfrage von ${requesterName} für „${project?.name}“ wurde angenommen.`,
    },
    join_request_was_declined: {
      en: `${requesterName}'s request to join "${project?.name}" was declined.`,
      de: `Die Mitmachanfrage von ${requesterName} für „${project?.name}“ wurde abgelehnt.`,
    },
    join_request_was_withdrawn: {
      en: `${requesterName} withdrew their request to join "${project?.name}".`,
      de: `${requesterName} hat die Mitmachanfrage für „${project?.name}“ zurückgezogen.`,
    },
    now_follows_your_organization: {
      en: "now follows your organisation",
      de: "folgt jetzt deiner Organisation",
    },
    just_shared_project: {
      en: "just shared a project",
      de: "hat gerade ein Projekt geteilt",
    },
    go_check_it_out: {
      en: "Go check it out!",
      de: "Schau es dir an!",
    },
  };
}
