import React from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";
import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import ProjectRegistrationsContent from "./ProjectRegistrationsContent";
import { EventRegistrationData, Project } from "../../types";

// ---------------------------------------------------------------------------
// Mocks
// ---------------------------------------------------------------------------

jest.mock("universal-cookie", () => {
  return jest.fn(() => ({ get: jest.fn(() => "test-token") }));
});

const mockApiRequest = jest.fn();
jest.mock("../../../public/lib/apiOperations", () => ({
  ...jest.requireActual("../../../public/lib/apiOperations"),
  apiRequest: (...args: any[]) => mockApiRequest(...args),
}));

// Modals are not under test here.
jest.mock("./EditEventRegistrationModal", () => () => null);
jest.mock("./SendEmailToGuestsModal", () => () => null);
jest.mock("./CancelGuestRegistrationModal", () => () => null);
jest.mock("./ViewRegistrationAnswersModal", () => () => null);

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function makeRow(id: number, firstName: string, numberOfSeats: number, cancelled = false) {
  return {
    id,
    user_first_name: firstName,
    user_last_name: "Guest",
    user_url_slug: `guest-${id}`,
    user_thumbnail_image: null,
    registered_at: "2026-10-01T10:00:00.000Z",
    cancelled_at: cancelled ? "2026-10-02T10:00:00.000Z" : null,
    cancellation_reason: null,
    number_of_seats: numberOfSeats,
    field_answers: [],
  };
}

function makeRegistration(overrides: Partial<EventRegistrationData> = {}): EventRegistrationData {
  return {
    max_participants: 20,
    max_seats_per_registration: 3,
    available_seats: 16,
    registration_end_date: "2099-03-31T23:59:00.000Z",
    status: "open",
    notify_admins: true,
    is_draft: false,
    registration_enabled: true,
    fields: [],
    last_guest_email_sent_at: null,
    ...overrides,
  };
}

function renderContent(eventRegistration: EventRegistrationData) {
  return render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ locale: "en" } as any}>
        <ProjectRegistrationsContent
          project={{ url_slug: "test-event", end_date: "2099-06-30T23:59:00.000Z" } as Project}
          eventRegistration={eventRegistration}
          onEventRegistrationUpdated={jest.fn()}
        />
      </UserContext.Provider>
    </ThemeProvider>
  );
}

beforeEach(() => {
  jest.clearAllMocks();
  mockApiRequest.mockResolvedValue({
    data: [makeRow(1, "Ada", 3), makeRow(2, "Bob", 1), makeRow(3, "Cy", 2, true)],
  });
});

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

describe("ProjectRegistrationsContent – seats", () => {
  it("shows a seats column and the per-registration maximum", async () => {
    renderContent(makeRegistration());
    await waitFor(() => expect(screen.getByText("Ada")).toBeInTheDocument());
    expect(screen.getByRole("columnheader", { name: "Seats" })).toBeInTheDocument();
    expect(screen.getByText("Max. seats per registration")).toBeInTheDocument();
  });

  it("totals seats of active registrations only in the footer", async () => {
    renderContent(makeRegistration());
    await waitFor(() => expect(screen.getByText("4 seats booked")).toBeInTheDocument());
  });

  it("hides the seats column and total for single-seat events", async () => {
    mockApiRequest.mockResolvedValue({ data: [makeRow(1, "Ada", 1)] });
    renderContent(makeRegistration({ max_seats_per_registration: 1 }));
    await waitFor(() => expect(screen.getByText("Ada")).toBeInTheDocument());
    expect(screen.queryByRole("columnheader", { name: "Seats" })).not.toBeInTheDocument();
    expect(screen.queryByText(/seats? booked/)).not.toBeInTheDocument();
  });
});

describe("ProjectRegistrationsContent – column selector", () => {
  // Labels are the organiser-chosen column names; titles/descriptions are the guest-facing texts.
  const fields: any[] = [
    {
      id: 1,
      label: "Veggie",
      field_type: "checkbox",
      order: 1,
      settings: { description: "<p>I would like a vegetarian meal</p>" },
    },
    {
      id: 2,
      label: "Diet",
      settings: { title: "Which diet do you follow?" },
      field_type: "option_select",
      order: 2,
      options: [{ id: 10, title: "Vegan" }],
    },
    { id: 3, label: "Note", field_type: "text", order: 3, settings: { title: "Anything else?" } },
    {
      id: 4,
      label: "Food",
      settings: { title: "What do you bring?" },
      field_type: "inventory",
      order: 4,
      options: [{ id: 11, title: "Salad" }],
    },
  ];

  function rowsWithAnswers() {
    return [
      {
        ...makeRow(1, "Ada", 1),
        field_answers: [
          { field: 1, value_boolean: true },
          { field: 2, value_option: 10 },
          { field: 3, value_text: "Hello there" },
          { field: 4, value_option: 11, value_number: 7 },
        ],
      },
      { ...makeRow(2, "Bob", 1), field_answers: [{ field: 1, value_boolean: false }] },
    ];
  }

  async function openPanel() {
    mockApiRequest.mockResolvedValue({ data: rowsWithAnswers() });
    renderContent(makeRegistration({ fields }));
    await waitFor(() => expect(screen.getByText("Ada")).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: /columns/i }));
    await screen.findByRole("checkbox", { name: "Diet" });
    return document.body;
  }

  it("hides custom columns by default and shows them after toggling", async () => {
    const panel = await openPanel();
    expect(screen.queryByRole("columnheader", { name: "Diet" })).not.toBeInTheDocument();
    fireEvent.click(within(panel).getByLabelText("Diet"));
    expect(screen.getByRole("columnheader", { name: "Diet" })).toBeInTheDocument();
    expect(screen.getByText("Vegan")).toBeInTheDocument();
  });

  it("names custom columns by field label, not by title or description", async () => {
    const panel = await openPanel();
    expect(within(panel).getByRole("checkbox", { name: "Veggie" })).toBeInTheDocument();
    expect(
      within(panel).queryByRole("checkbox", { name: "I would like a vegetarian meal" })
    ).not.toBeInTheDocument();
    expect(
      within(panel).queryByRole("checkbox", { name: "Which diet do you follow?" })
    ).not.toBeInTheDocument();
  });

  it("does not show a search field in the panel", async () => {
    await openPanel();
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
  });

  it("lists inventory item and amount with a localised suffix and shows their values", async () => {
    const panel = await openPanel();
    fireEvent.click(within(panel).getByLabelText("Food - item"));
    fireEvent.click(within(panel).getByLabelText("Food - amount"));
    expect(screen.getByRole("columnheader", { name: "Food - item" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Food - amount" })).toBeInTheDocument();
    expect(screen.getByText("Salad")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
  });

  it("never offers technical columns, not even via show all", async () => {
    const panel = await openPanel();
    for (const name of [
      "Registration date (ISO)",
      "Cancellation date (ISO)",
      "Cancellation reason",
    ]) {
      expect(within(panel).queryByRole("checkbox", { name })).not.toBeInTheDocument();
    }
    fireEvent.click(within(panel).getByRole("checkbox", { name: /show\/hide all/i }));
    expect(screen.getByRole("columnheader", { name: "Diet" })).toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "Registration date (ISO)" })
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("columnheader", { name: "Cancellation reason" })
    ).not.toBeInTheDocument();
  });

  it("renders a check mark for true only, and text for text answers", async () => {
    const panel = await openPanel();
    fireEvent.click(within(panel).getByLabelText("Veggie"));
    fireEvent.click(within(panel).getByLabelText("Note"));
    expect(screen.getAllByRole("img", { name: "Yes" })).toHaveLength(1);
    expect(screen.getByText("Hello there")).toBeInTheDocument();
  });

  it("keeps the name columns when hiding all columns", async () => {
    const panel = await openPanel();
    const toggleAll = within(panel).getByRole("checkbox", { name: /show\/hide all/i });
    // Show everything, then hide everything again.
    fireEvent.click(toggleAll);
    expect(screen.getByRole("columnheader", { name: "Diet" })).toBeInTheDocument();
    fireEvent.click(toggleAll);
    expect(screen.queryByRole("columnheader", { name: "Diet" })).not.toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "First name" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Last name" })).toBeInTheDocument();
  });
});
