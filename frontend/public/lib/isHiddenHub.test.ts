import isHiddenHub from "./isHiddenHub";

const hub = (importance?: number, parent_hub?: any) => ({
  landing_page_component: "",
  hub_type: "location hub",
  importance,
  parent_hub,
});

describe("isHiddenHub", () => {
  it("is false without hub data", () => {
    expect(isHiddenHub(null)).toBe(false);
    expect(isHiddenHub(undefined)).toBe(false);
  });

  it("is true for a hub with importance 0", () => {
    expect(isHiddenHub(hub(0))).toBe(true);
  });

  it("is false for a visible hub", () => {
    expect(isHiddenHub(hub(50))).toBe(false);
  });

  it("is false when importance is missing", () => {
    expect(isHiddenHub(hub(undefined))).toBe(false);
  });

  it("is true for a sub-hub of a hidden parent hub", () => {
    expect(isHiddenHub(hub(100, { importance: 0 }))).toBe(true);
  });

  it("is false for a sub-hub of a visible parent hub", () => {
    expect(isHiddenHub(hub(100, { importance: 100 }))).toBe(false);
  });
});
