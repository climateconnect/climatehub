import { GetServerSidePropsContext } from "next";
import { getHubEventsServerSideProps } from "../../pages/hubs/[hubUrl]/events/index";
import { getHubDataResult } from "./getHubData";
import { getAllHubs } from "./hubOperations";

jest.mock("./getHubData", () => ({
  getHubDataResult: jest.fn(),
  getLinkedHubsData: jest.fn().mockResolvedValue([]),
}));
jest.mock("./getOptions", () => ({
  getSectorOptions: jest.fn().mockResolvedValue([]),
}));
jest.mock("./apiOperations", () => ({
  apiRequest: jest.fn().mockResolvedValue({ data: { results: [], next: null } }),
}));
jest.mock("./hubOperations", () => ({
  ...jest.requireActual("./hubOperations"),
  getAllHubs: jest.fn(),
}));
jest.mock("../../src/hooks/featureToggles", () => ({
  getFeatureTogglesFromRequest: jest
    .fn()
    .mockResolvedValue({ featureToggles: { EVENT_CALENDAR_FEATURE: true } }),
}));
jest.mock("../../src/themes/fetchHubTheme", () => ({
  __esModule: true,
  default: jest.fn().mockResolvedValue(null),
}));
jest.mock("../../src/components/hub/HubPageLayout", () => () => null);
jest.mock("../../src/components/eventCalendar/EventCalendarContent", () => () => null);

const mockedGetHubData = getHubDataResult as jest.MockedFunction<typeof getHubDataResult>;
const mockedGetAllHubs = getAllHubs as jest.MockedFunction<typeof getAllHubs>;

const makeCtx = (query: Record<string, string>, locale = "en") =>
  (({ query, locale, req: { cookies: {} } } as unknown) as GetServerSidePropsContext);

describe("getHubEventsServerSideProps", () => {
  beforeEach(() => {
    mockedGetHubData.mockReset();
    // the hub list only contains visible hubs
    mockedGetAllHubs.mockResolvedValue([{ url_slug: "erlangen" }]);
  });

  it("renders the calendar of a hidden hub that is not in the hub list", async () => {
    mockedGetHubData.mockResolvedValue({
      hubData: { url_slug: "bremerhaven", name: "Bremerhaven" } as any,
      notFound: false,
    });

    const result: any = await getHubEventsServerSideProps(makeCtx({ hubUrl: "bremerhaven" }));

    expect(result.notFound).toBeUndefined();
    expect(result.props.hubData.url_slug).toBe("bremerhaven");
    expect(mockedGetHubData).toHaveBeenCalledWith("bremerhaven", "en");
  });

  it("looks up a sub-hub as parent_sub", async () => {
    mockedGetHubData.mockResolvedValue({
      hubData: { url_slug: "erlangen_zerowaste", name: "Zero Waste" } as any,
      notFound: false,
    });

    const result: any = await getHubEventsServerSideProps(
      makeCtx({ hubUrl: "erlangen", subHub: "zerowaste" })
    );

    expect(result.props.subHubUrl).toBe("erlangen_zerowaste");
    expect(mockedGetHubData).toHaveBeenCalledWith("erlangen_zerowaste", "en");
  });

  it("returns 404 when the hub does not exist", async () => {
    mockedGetHubData.mockResolvedValue({ hubData: null, notFound: true });

    const result: any = await getHubEventsServerSideProps(makeCtx({ hubUrl: "unknown" }));

    expect(result).toEqual({ notFound: true });
  });

  it("still renders when the hub lookup fails for another reason", async () => {
    mockedGetHubData.mockResolvedValue({ hubData: null, notFound: false });

    const result: any = await getHubEventsServerSideProps(makeCtx({ hubUrl: "erlangen" }));

    expect(result.notFound).toBeUndefined();
    expect(result.props.hubData).toBeNull();
  });
});
