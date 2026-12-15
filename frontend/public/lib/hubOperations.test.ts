import { getHubSlugsFromQuery } from "./hubOperations";
import { getParentHubSlug } from "./hubSlug";

describe("getHubSlugsFromQuery", () => {
  it("resolves the hub slug from the ?hub= query param", () => {
    expect(getHubSlugsFromQuery({ hub: "erlangen" })).toEqual({
      hubUrl: "erlangen",
      browseHubSlug: "erlangen",
    });
  });

  it("resolves the hub slug from the /hubs/<slug> path param (preferred)", () => {
    expect(getHubSlugsFromQuery({ hubUrl: "erlangen" }).hubUrl).toBe("erlangen");
  });

  it("prefers the path param over ?hub= when both are present", () => {
    expect(getHubSlugsFromQuery({ hubUrl: "erlangen", hub: "marburg" }).hubUrl).toBe("erlangen");
  });

  it("keeps the parent hub but scopes the browse data to the sub-hub on sub-hub paths", () => {
    expect(getHubSlugsFromQuery({ hubUrl: "perth", subHub: "energy" })).toEqual({
      hubUrl: "perth",
      browseHubSlug: "perth_energy",
      subHubSegment: "energy",
    });
  });

  it("reduces a sub-hub slug in ?hub= to the parent hub", () => {
    expect(getHubSlugsFromQuery({ hub: "perth_climatecafe" })).toEqual({
      hubUrl: "perth",
      browseHubSlug: "perth",
    });
  });

  it("returns no hub when no hub is present", () => {
    expect(getHubSlugsFromQuery({})).toEqual({});
  });
});

describe("getParentHubSlug", () => {
  it("returns the parent slug of a sub-hub slug", () => {
    expect(getParentHubSlug("perth_energy")).toBe("perth");
  });

  it("returns a top-level slug unchanged", () => {
    expect(getParentHubSlug("erlangen")).toBe("erlangen");
  });
});
