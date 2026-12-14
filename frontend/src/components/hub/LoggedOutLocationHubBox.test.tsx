import React from "react";
import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";
import UserContext from "../context/UserContext";
import { HubContext } from "../context/HubContext";
import LoggedOutLocationHubBox from "./LoggedOutLocationHubBox";

jest.mock("@mui/material", () => {
  const actual = jest.requireActual("@mui/material");
  return {
    ...actual,
    useMediaQuery: () => false,
  };
});

function renderBox({
  hubUrl,
  subHubSegment,
  location,
}: {
  hubUrl: string;
  subHubSegment?: string;
  location: string;
}) {
  return render(
    <UserContext.Provider value={{ locale: "en" } as any}>
      <HubContext.Provider
        value={{
          hubUrl,
          browseHubSlug: subHubSegment ? `${hubUrl}_${subHubSegment}` : hubUrl,
          subHubSegment,
          hubData: null,
          hubTheme: null,
          hubs: [],
        }}
      >
        <LoggedOutLocationHubBox headline="Headline" isLocationHub location={location} />
      </HubContext.Provider>
    </UserContext.Provider>
  );
}

describe("LoggedOutLocationHubBox", () => {
  it("shows the sub-hub welcome text, although the hub name differs from the parent slug", () => {
    renderBox({ hubUrl: "perth", subHubSegment: "energy", location: "Energy" });

    expect(screen.getByText(/Supported by The HEAT Project Scotland/)).toBeInTheDocument();
  });

  it("shows the reasons to join on the parent hub", () => {
    renderBox({ hubUrl: "perth", location: "Perth & Kinross" });

    // the hub name, not the slug, is used inside the sentence
    expect(
      screen.getByText("Find how to best get involved in Perth & Kinross")
    ).toBeInTheDocument();
    expect(screen.queryByText(/Supported by/)).not.toBeInTheDocument();
  });
});
