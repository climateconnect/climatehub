import { renderHook } from "@testing-library/react";
import React, { ReactNode } from "react";
import useCreateShareRecord from "./useCreateShareRecord";
import UserContext from "../context/UserContext";
import { SHARE_OPTIONS } from "./shareOptions";

const mockApiRequest = jest.fn();
const mockCookieGet = jest.fn();

jest.mock("universal-cookie", () => {
  return jest.fn().mockImplementation(() => ({
    get: (name: string) => mockCookieGet(name),
  }));
});

jest.mock("../../../public/lib/apiOperations", () => ({
  apiRequest: (...args: any[]) => mockApiRequest(...args),
}));

const wrapper = ({ children }: { children: ReactNode }) => (
  <UserContext.Provider value={{ locale: "en" } as any}>{children}</UserContext.Provider>
);

describe("useCreateShareRecord", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockApiRequest.mockResolvedValue({});
    mockCookieGet.mockImplementation((name: string) =>
      name === "auth_token" ? "test-auth-token" : undefined
    );
  });

  it("sends the auth_token so shares by logged-in users are attributed to them", () => {
    const { result } = renderHook(
      () => useCreateShareRecord("/api/projects/x/set_shared_project/"),
      {
        wrapper,
      }
    );

    result.current(SHARE_OPTIONS.whatsapp);

    expect(mockCookieGet).toHaveBeenCalledWith("auth_token");
    expect(mockApiRequest).toHaveBeenCalledWith(
      expect.objectContaining({
        method: "post",
        url: "/api/projects/x/set_shared_project/",
        payload: { shared_via: SHARE_OPTIONS.whatsapp },
        token: "test-auth-token",
      })
    );
  });
});
