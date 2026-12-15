import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import "@testing-library/jest-dom";
import { ThemeProvider } from "@mui/material/styles";

import theme from "../../themes/theme";
import UserContext from "../context/UserContext";
import ManageProjectMembers from "./ManageProjectMembers";
import { apiRequest, redirect } from "../../../public/lib/apiOperations";
import ROLE_TYPES from "../../../public/data/role_types";

jest.mock("../../../public/lib/apiOperations");
jest.mock("../manageMembers/ManageMembers", () => ({ __esModule: true, default: () => null }));

const creatorRole = { id: 1, role_type: ROLE_TYPES.all_type };
const memberRole = { id: 3, role_type: ROLE_TYPES.read_only_type };
const creator = { id: 1, member_id: 10, role: creatorRole };
const members = [creator, { id: 2, member_id: 11, role: memberRole }];
const newMember = { id: 3, role: memberRole };

const renderPage = (currentMembers) =>
  render(
    <ThemeProvider theme={theme}>
      <UserContext.Provider value={{ locale: "en" } as any}>
        <ManageProjectMembers
          user={{ id: 1 }}
          members={members}
          currentMembers={currentMembers}
          setCurrentMembers={jest.fn()}
          rolesOptions={[creatorRole, memberRole]}
          project={{ id: 7, url_slug: "proj" }}
          token="token"
          availabilityOptions={[]}
        />
      </UserContext.Provider>
    </ThemeProvider>
  );

const save = () => fireEvent.click(screen.getByRole("button", { name: /save/i }));

describe("ManageProjectMembers save", () => {
  beforeEach(() => jest.clearAllMocks());

  it("redirects with the success message only after all calls have finished", async () => {
    let finishAdd;
    (apiRequest as jest.Mock).mockImplementation(({ method }) =>
      method === "post"
        ? new Promise((resolve) => {
            finishAdd = resolve;
          })
        : Promise.resolve({ data: {} })
    );
    // the second member is removed, a new member is added
    renderPage([creator, newMember]);
    save();

    await waitFor(() => expect(apiRequest).toHaveBeenCalledTimes(2));
    expect(redirect).not.toHaveBeenCalled();

    finishAdd({ data: {} });
    await waitFor(() => expect(redirect).toHaveBeenCalledTimes(1));
    const [path, data] = (redirect as jest.Mock).mock.calls[0];
    expect(path).toBe("/projects/proj");
    expect(data.message).toBeDefined();
    expect(data.errorMessage).toBeUndefined();
  });

  it("redirects with the error message once every call has finished and one failed", async () => {
    let finishDelete;
    (apiRequest as jest.Mock).mockImplementation(({ method }) =>
      method === "post"
        ? Promise.reject(new Error("add failed"))
        : new Promise((resolve) => {
            finishDelete = resolve;
          })
    );
    jest.spyOn(console, "log").mockImplementation(() => {});
    renderPage([creator, newMember]);
    save();

    await waitFor(() => expect(apiRequest).toHaveBeenCalledTimes(2));
    expect(redirect).not.toHaveBeenCalled();

    finishDelete({ data: {} });
    await waitFor(() => expect(redirect).toHaveBeenCalledTimes(1));
    const [, data] = (redirect as jest.Mock).mock.calls[0];
    expect(data.errorMessage).toBeDefined();
    expect(data.message).toBeUndefined();
  });

  it("ignores a second submit while the save is running", async () => {
    let finishAdd;
    (apiRequest as jest.Mock).mockImplementation(
      () =>
        new Promise((resolve) => {
          finishAdd = resolve;
        })
    );
    const { container } = renderPage([...members, newMember]);
    const form = container.querySelector("form") as HTMLFormElement;
    fireEvent.submit(form);
    fireEvent.submit(form);

    await waitFor(() => expect(screen.getByRole("button", { name: /save/i })).toBeDisabled());
    expect(apiRequest).toHaveBeenCalledTimes(1);

    finishAdd({ data: {} });
    await waitFor(() => expect(redirect).toHaveBeenCalledTimes(1));
  });

  it("makes no call and no redirect when validation fails, and allows saving again", async () => {
    const alertSpy = jest.spyOn(window, "alert").mockImplementation(() => {});
    // no creator left
    renderPage([{ ...creator, role: memberRole }]);
    save();

    await waitFor(() => expect(alertSpy).toHaveBeenCalled());
    expect(apiRequest).not.toHaveBeenCalled();
    expect(redirect).not.toHaveBeenCalled();
    await waitFor(() => expect(screen.getByRole("button", { name: /save/i })).toBeEnabled());
  });
});
