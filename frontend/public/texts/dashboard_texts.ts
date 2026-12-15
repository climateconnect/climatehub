const DE_IM_PREFIXES = ["Landkreis", "Kreis"];

function getDePreposition(hubName?: string): string {
  if (hubName && DE_IM_PREFIXES.some((prefix) => hubName.startsWith(prefix))) {
    return "im";
  }
  return "in";
}

export default function getDashboardTexts({ user, hubName }) {
  const dePrep = getDePreposition(hubName);
  return {
    climate_protection_in: {
      en: "Climate action in ",
      de: "Klimaschutz in ",
    },
    welcome_message_logged_in: {
      en: `Hi ${user?.first_name}! Let's make ${hubName} climate neutral together!`,
      de: `Hi ${user?.first_name}! Lass uns gemeinsam ${hubName} klimaneutral machen!`,
    },
    welcome_message_logged_out: {
      en: `Great that you're here! Here you can see what is being done for the climate in ${hubName} and how you can get involved!`,
      de: `Schön, dass du da bist! Hier siehst du, was ${dePrep} ${hubName} für das Klima getan wird und kannst mitmachen!`,
    },
    share_project: {
      en: "Share a project",
      de: "Ein Projekt teilen",
    },
    create_organization: {
      en: "Create an organisation",
      de: "Eine Organisation erstellen",
    },
    profile: {
      en: "Profile",
      de: "Profil",
    },
    find_engagement: {
      en: `Find how to best get involved in ${hubName}`,
      de: `Finde dein passendes Engagement ${dePrep} ${hubName}`,
    },
    share_your_climate_project: {
      en: "Share your project with others",
      de: "Teile dein Projekt mit anderen",
    },
    find_collaborators_for_your_idea: {
      en: "Find collaborators for your climate idea",
      de: "Finde Mitstreiter:innen für deine Klimaidee",
    },
    sign_up_now_to_make_a_difference: {
      en: "Sign up now to make a difference",
      de: "Jetzt anmelden und einen Unterschied machen",
    },
  };
}
