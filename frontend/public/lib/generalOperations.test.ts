import { getParams } from "./generalOperations";

describe("getParams", () => {
  it("reads the query params", () => {
    expect(getParams("https://x.org/projects/p?message=Hi&show_likes=true")).toEqual({
      message: "Hi",
      show_likes: "true",
    });
  });

  it("ignores the hash, so a tab doesn't end up in the last value", () => {
    expect(getParams("https://x.org/projects/p?message=Left%20it#team")).toEqual({
      message: "Left%20it",
    });
    expect(getParams("https://x.org/projects/p?openRegistration=true#team")).toEqual({
      openRegistration: "true",
    });
  });

  it("ignores a question mark inside the hash", () => {
    expect(getParams("https://x.org/projects/p#team?foo=1")).toEqual([]);
  });

  it("returns an empty result without params", () => {
    expect(getParams("https://x.org/projects/p")).toEqual([]);
    expect(getParams("")).toEqual([]);
  });
});
