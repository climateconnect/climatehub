/**
 * LocationSearchBar with the real LocationIQ autocomplete
 * (LOCATIONIQ_AUTOCOMPLETE + LOCATIONIQ_REAL_AUTOCOMPLETE on): unfiltered
 * two-line options, selection by object, hub handling per `locationContext`,
 * and the "outside the hub" info text.
 *
 * Spec: doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md
 */

import React from "react";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ThemeProvider } from "@mui/material/styles";
import "@testing-library/jest-dom";

import theme from "../../themes/theme";

import LocationSearchBar, { LocationContext } from "./LocationSearchBar";
import { apiRequest } from "../../../public/lib/apiOperations";
import { useFeatureToggles } from "../featureToggle";
import UserContext from "../context/UserContext";
import { HubContext } from "../context/HubContext";

jest.mock("axios");
jest.mock("../../../public/lib/apiOperations");
jest.mock("../featureToggle");

const mockedApiRequest = apiRequest as jest.MockedFunction<typeof apiRequest>;
const mockedUseFeatureToggles = useFeatureToggles as jest.MockedFunction<any>;

const PROXY_DEBOUNCE_MS = 400;

// Shaped like the proxy's MODE_AUTOCOMPLETE response (normalized results).
const result = (overrides) => ({
  osm_type: "relation",
  class: "boundary",
  type: "administrative",
  lat: "48.2",
  lon: "7.8",
  geojson: { type: null, coordinates: null },
  source: "autocomplete",
  ...overrides,
});

const HERBOLZHEIM_EMMENDINGEN = result({
  osm_id: "1",
  display_place: "Herbolzheim",
  display_address: "Landkreis Emmendingen, Baden-Württemberg, Germany",
  display_name: "Herbolzheim, Landkreis Emmendingen, Baden-Württemberg, Germany",
  address: {
    name: "Herbolzheim",
    city: "Herbolzheim",
    county: "Landkreis Emmendingen",
    state: "Baden-Württemberg",
    country: "Germany",
    country_code: "de",
  },
});
const HERBOLZHEIM_NEUDENAU = result({
  osm_id: "2",
  display_place: "Herbolzheim",
  display_address: "Neudenau, Landkreis Heilbronn, Baden-Württemberg, Germany",
  display_name: "Herbolzheim, Neudenau, Landkreis Heilbronn, Baden-Württemberg, Germany",
  address: {
    name: "Herbolzheim",
    city: "Herbolzheim",
    county: "Landkreis Heilbronn",
    state: "Baden-Württemberg",
    country: "Germany",
    country_code: "de",
  },
});
// No importance and a class the legacy filter banned — must still be shown.
const CAFE = result({
  osm_id: "3",
  osm_type: "node",
  class: "amenity",
  type: "cafe",
  lat: "49.6",
  lon: "11.0",
  geojson: { type: "Point", coordinates: [11.0, 49.6] },
  display_place: "Café Herbolzheim",
  display_address: "Hauptstraße 1, Herbolzheim, Germany",
  display_name: "Café Herbolzheim, Hauptstraße 1, Herbolzheim, Germany",
  address: {
    name: "Café Herbolzheim",
    road: "Hauptstraße",
    house_number: "1",
    city: "Herbolzheim",
    country: "Germany",
  },
});

const ERLANGEN_HUB = { url_slug: "erlangen", name: "Erlangen", hub_type: "location hub" };
// As in production: Perth is a location hub (Perth & Kinross) with sector
// sub-hubs such as perth_energy.
const PERTH_HUB = { url_slug: "perth", name: "Perth & Kinross", hub_type: "location hub" };
const PERTH_ENERGY_HUB = {
  url_slug: "perth_energy",
  name: "Energy",
  hub_type: "sector hub",
  parent_hub: { url_slug: "perth", name: "Perth & Kinross", hub_type: "location hub" },
};

const setToggles = ({ real = true }: { real?: boolean } = {}) => {
  const values = { LOCATIONIQ_AUTOCOMPLETE: true, LOCATIONIQ_REAL_AUTOCOMPLETE: real };
  mockedUseFeatureToggles.mockReturnValue({
    toggles: values,
    isEnabled: (feature: string, fallback = false) => values[feature] ?? fallback,
    isLoading: false,
    error: null,
    environment: "development",
  });
};

let autocompleteResults: any[] = [];
let coverageResponse: any = { applies: true, covered: true };

const autocompleteCalls = () =>
  mockedApiRequest.mock.calls
    .map((call) => call[0])
    .filter((args) => args?.url?.includes("/api/location_autocomplete/"));

const coverageCalls = () =>
  mockedApiRequest.mock.calls
    .map((call) => call[0])
    .filter((args) => args?.url?.includes("/location_coverage/"));

type RenderArgs = {
  locale?: string;
  hub?: any;
  locationContext?: LocationContext;
  onSelect?: jest.Mock;
  value?: any;
  coverageEntity?: any;
  disabled?: boolean;
};

const renderSearchBar = ({
  locale = "en",
  hub = null,
  locationContext,
  onSelect = jest.fn(),
  value,
  coverageEntity,
  disabled,
}: RenderArgs = {}) => {
  const hubUrl = hub?.url_slug ?? "";
  render(
    <ThemeProvider theme={theme}>
      <HubContext.Provider value={{ hubUrl, hubData: hub, hubTheme: null, hubs: [] }}>
        <UserContext.Provider value={{ locale, hubUrl } as any}>
          <LocationSearchBar
            label="Location"
            locationContext={locationContext}
            onSelect={onSelect}
            value={value}
            coverageEntity={coverageEntity}
            disabled={disabled}
          />
        </UserContext.Provider>
      </HubContext.Provider>
    </ThemeProvider>
  );
  return screen.getByRole("combobox") as HTMLInputElement;
};

const advance = async (ms: number) => {
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
};

const typeAndWait = async (input: HTMLInputElement, query: string) => {
  fireEvent.change(input, { target: { value: query } });
  await advance(PROXY_DEBOUNCE_MS + 100);
  await waitFor(() => expect(autocompleteCalls().length).toBeGreaterThan(0));
};

const openOptions = async (input: HTMLInputElement) => {
  fireEvent.keyDown(input, { key: "ArrowDown" });
  return within(await screen.findByRole("listbox"));
};

describe("LocationSearchBar with the real autocomplete", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
    setToggles();
    autocompleteResults = [HERBOLZHEIM_EMMENDINGEN, HERBOLZHEIM_NEUDENAU, CAFE];
    coverageResponse = { applies: true, covered: true };
    mockedApiRequest.mockImplementation(async (args: any) => {
      if (args.url.includes("/location_coverage/")) {
        return { status: 200, data: coverageResponse } as any;
      }
      return { status: 200, data: autocompleteResults } as any;
    });
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("shows every result in upstream order, on two lines, without filtering", async () => {
    const input = renderSearchBar();
    await typeAndWait(input, "Herbolzheim");
    const listbox = await openOptions(input);

    const options = listbox.getAllByRole("option");
    expect(options).toHaveLength(3);
    expect(options[0]).toHaveTextContent("Herbolzheim");
    expect(options[0]).toHaveTextContent("Landkreis Emmendingen, Baden-Württemberg, Germany");
    expect(options[1]).toHaveTextContent("Neudenau, Landkreis Heilbronn");
    // The café would have been dropped by the legacy class/importance filter.
    expect(options[2]).toHaveTextContent("Café Herbolzheim");
  });

  it("selects exactly the clicked one of two same-named places", async () => {
    const onSelect = jest.fn();
    const input = renderSearchBar({ onSelect });
    await typeAndWait(input, "Herbolzheim");
    const listbox = await openOptions(input);

    fireEvent.click(listbox.getAllByRole("option")[1]);

    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect.mock.calls[0][0].osm_id).toBe("2");
  });

  it("names a concrete place like a venue and an area like an area", async () => {
    const onSelect = jest.fn();
    const input = renderSearchBar({ onSelect });
    await typeAndWait(input, "Herbolzheim");

    fireEvent.click((await openOptions(input)).getAllByRole("option")[2]);
    expect(onSelect.mock.calls[0][0].simple_name).toBe(
      "Café Herbolzheim, Hauptstraße 1, Herbolzheim, Germany"
    );
  });

  it("sends the page language", async () => {
    const input = renderSearchBar({ locale: "de" });
    await typeAndWait(input, "Pots");
    expect(autocompleteCalls()[0].url).toContain("accept-language=de");
  });

  it.each<[LocationContext | undefined, boolean]>([
    ["filter", true],
    ["entity", false],
    ["personal", false],
    [undefined, false],
  ])("in a location hub, locationContext=%s sends hub: %s", async (context, sendsHub) => {
    const input = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: context });
    await typeAndWait(input, "Schloss");
    expect(autocompleteCalls()[0].url.includes("hub=erlangen")).toBe(sendsHub);
  });

  it.each<[string, any, LocationContext, boolean]>([
    ["perth", PERTH_HUB, "filter", true],
    ["perth", PERTH_HUB, "entity", true],
    ["perth", PERTH_HUB, "personal", false],
    ["perth_energy", PERTH_ENERGY_HUB, "filter", true],
    ["perth_energy", PERTH_ENERGY_HUB, "entity", true],
    ["perth_energy", PERTH_ENERGY_HUB, "personal", false],
  ])(
    "in the %s hub, locationContext=%s restricts to the UK: %s",
    async (_slug, hub, context, uk) => {
      const input = renderSearchBar({ hub, locationContext: context });
      await typeAndWait(input, "Perth");
      expect(autocompleteCalls()[0].url.includes("countrycodes=gb")).toBe(uk);
    }
  );

  it("a Perth sub-hub's create/edit form searches the whole UK, without a hub area", async () => {
    const input = renderSearchBar({ hub: PERTH_ENERGY_HUB, locationContext: "entity" });
    await typeAndWait(input, "Edinburgh");
    const url = autocompleteCalls()[0].url;
    expect(url).toContain("countrycodes=gb");
    expect(url).not.toContain("hub=");
  });

  it("doesn't offer Global in a Perth sub-hub's create/edit form", async () => {
    autocompleteResults = [];
    const input = renderSearchBar({ hub: PERTH_ENERGY_HUB, locationContext: "entity" });
    await typeAndWait(input, "Glob");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.queryByText("Global")).not.toBeInTheDocument();
  });

  it("keeps the legacy paths unchanged: no UK restriction in Perth sub-hubs", async () => {
    setToggles({ real: false });
    const input = renderSearchBar({ hub: PERTH_ENERGY_HUB, locationContext: "entity" });
    await typeAndWait(input, "Perth");
    expect(autocompleteCalls()[0].url).not.toContain("countrycodes=gb");
  });

  it("rewrites perthshire through the alias", async () => {
    const input = renderSearchBar();
    await typeAndWait(input, "perthshire");
    expect(autocompleteCalls()[0].url).toContain("q=Perth%20and%20Kinross");
  });

  it("offers Global only when the search isn't restricted", async () => {
    autocompleteResults = [];
    const free = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "entity" });
    await typeAndWait(free, "Glob");
    expect((await openOptions(free)).getByText("Global")).toBeInTheDocument();
  });

  it("doesn't offer Global in a restricted hub filter", async () => {
    autocompleteResults = [];
    const restricted = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "filter" });
    await typeAndWait(restricted, "Glob");
    fireEvent.keyDown(restricted, { key: "ArrowDown" });
    expect(screen.queryByText("Global")).not.toBeInTheDocument();
  });

  it("keeps the legacy filtering while LOCATIONIQ_REAL_AUTOCOMPLETE is off", async () => {
    setToggles({ real: false });
    autocompleteResults = [
      { ...CAFE, source: undefined, importance: 0.1 },
      {
        ...HERBOLZHEIM_EMMENDINGEN,
        source: undefined,
        importance: 0.6,
        address: { town: "Herbolzheim", country: "Germany" },
      },
    ];
    const input = renderSearchBar();
    await typeAndWait(input, "Herbolzheim");
    expect(autocompleteCalls()[0].url).not.toContain("accept-language");

    const options = (await openOptions(input)).getAllByRole("option");
    expect(options).toHaveLength(1);
    expect(options[0]).not.toHaveTextContent("Café");
  });
});

describe("'Outside the hub' info text", () => {
  const selectFirst = async (input: HTMLInputElement) => {
    await typeAndWait(input, "Berlin");
    fireEvent.click((await openOptions(input)).getAllByRole("option")[0]);
  };

  beforeEach(() => {
    jest.clearAllMocks();
    jest.useFakeTimers();
    setToggles();
    autocompleteResults = [CAFE];
    coverageResponse = { applies: true, covered: false };
    mockedApiRequest.mockImplementation(async (args: any) => {
      if (args.url.includes("/location_coverage/")) {
        return { status: 200, data: coverageResponse } as any;
      }
      return { status: 200, data: autocompleteResults } as any;
    });
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("shows in the user's language, with a '!' icon, after picking an outside location", async () => {
    const input = renderSearchBar({ locale: "de", hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);

    const info = await screen.findByTestId("location-outside-hub-info");
    expect(info).toHaveTextContent(
      "Dieser Ort liegt außerhalb des ClimateHubs Erlangen. Dein Eintrag wird deshalb nicht auf der Seite des Hubs Erlangen angezeigt."
    );
    // Helper-text styling, not an alert box.
    expect(info).toHaveClass("MuiFormHelperText-root");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(info.querySelector("svg[data-testid='ErrorOutlineIcon']")).toHaveAttribute(
      "aria-hidden",
      "true"
    );
    expect(input.getAttribute("aria-describedby")).toContain(info.id);
    expect(coverageCalls()[0].url).toBe("/api/hubs/erlangen/location_coverage/");
    expect(coverageCalls()[0].payload.osm_id).toBe("3");
  });

  it("shows the English text on English pages", async () => {
    const input = renderSearchBar({ locale: "en", hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);
    expect(await screen.findByTestId("location-outside-hub-info")).toHaveTextContent(
      "This location is outside the Erlangen ClimateHub, so your entry won't be listed on the Erlangen hub page."
    );
  });

  it("doesn't show for a location inside the hub", async () => {
    coverageResponse = { applies: true, covered: true };
    const input = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);
    await waitFor(() => expect(coverageCalls()).toHaveLength(1));
    expect(screen.queryByTestId("location-outside-hub-info")).not.toBeInTheDocument();
  });

  it("disappears when the user changes the location", async () => {
    const input = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);
    await screen.findByTestId("location-outside-hub-info");

    fireEvent.change(input, { target: { value: "" } });

    expect(screen.queryByTestId("location-outside-hub-info")).not.toBeInTheDocument();
  });

  it("checks the saved location when an edit page loads", async () => {
    renderSearchBar({
      hub: ERLANGEN_HUB,
      locationContext: "entity",
      value: "Berlin, Germany",
      coverageEntity: { type: "project", slug: "my-project" },
    });

    expect(await screen.findByTestId("location-outside-hub-info")).toBeInTheDocument();
    expect(coverageCalls()[0].payload).toEqual({
      entity_type: "project",
      entity_slug: "my-project",
    });
  });

  it("ignores the answer for an earlier selection", async () => {
    let resolveFirst: (_value: any) => void = () => {};
    mockedApiRequest.mockImplementation((args: any) => {
      if (args.url.includes("/location_coverage/")) {
        if (coverageCalls().length === 1) {
          // The first check answers late, after the field was changed.
          return new Promise((resolve) => {
            resolveFirst = resolve;
          });
        }
        return Promise.resolve({ status: 200, data: coverageResponse } as any);
      }
      return Promise.resolve({ status: 200, data: autocompleteResults } as any);
    });
    const input = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);
    fireEvent.change(input, { target: { value: "" } });

    await act(async () => {
      resolveFirst({ status: 200, data: { applies: true, covered: false } });
    });

    expect(screen.queryByTestId("location-outside-hub-info")).not.toBeInTheDocument();
  });

  it.each<[string, RenderArgs]>([
    ["hub filters", { hub: ERLANGEN_HUB, locationContext: "filter" }],
    ["signup / edit profile", { hub: ERLANGEN_HUB, locationContext: "personal" }],
    ["outside hubs", { locationContext: "entity" }],
    ["a disabled field", { hub: ERLANGEN_HUB, locationContext: "entity", disabled: true }],
  ])("never shows and never checks in %s", async (_label, args) => {
    const input = renderSearchBar(args);
    if (!args.disabled) await selectFirst(input);
    await advance(100);
    expect(coverageCalls()).toHaveLength(0);
    expect(screen.queryByTestId("location-outside-hub-info")).not.toBeInTheDocument();
  });

  it.each([
    ["the Perth hub", PERTH_HUB, "perth", "Perth & Kinross"],
    // Perth sub-hubs are named after Perth & Kinross, whose area they share.
    ["a Perth sub-hub", PERTH_ENERGY_HUB, "perth_energy", "Perth & Kinross"],
    // Any other sub-hub of a location hub keeps its own name (spec §3.3).
    [
      "another location hub's sub-hub",
      {
        url_slug: "erlangen_energy",
        name: "Erlangen Energy",
        hub_type: "sector hub",
        parent_hub: { url_slug: "erlangen", name: "Erlangen", hub_type: "location hub" },
      },
      "erlangen_energy",
      "Erlangen Energy",
    ],
  ])("shows in %s, like in any location hub", async (_label, hub, slug, hubName) => {
    const input = renderSearchBar({ hub, locationContext: "entity" });
    await selectFirst(input);

    const info = await screen.findByTestId("location-outside-hub-info");
    expect(info).toHaveTextContent(`outside the ${hubName} ClimateHub`);
    expect(coverageCalls()[0].url).toBe(`/api/hubs/${slug}/location_coverage/`);
  });

  it("shows nothing if the check fails", async () => {
    jest.spyOn(console, "warn").mockImplementation(() => {});
    mockedApiRequest.mockImplementation(async (args: any) => {
      if (args.url.includes("/location_coverage/")) throw new Error("network");
      return { status: 200, data: autocompleteResults } as any;
    });
    const input = renderSearchBar({ hub: ERLANGEN_HUB, locationContext: "entity" });
    await selectFirst(input);
    await waitFor(() => expect(coverageCalls()).toHaveLength(1));
    expect(screen.queryByTestId("location-outside-hub-info")).not.toBeInTheDocument();
  });
});
