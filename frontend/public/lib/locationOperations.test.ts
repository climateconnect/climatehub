import {
  getAutocompleteSimpleName,
  getDisplayLocationFromExactLocation,
  getDisplayLocationFromLocation,
  isConcretePlaceResult,
  parseLocation,
} from "./locationOperations";
const GIVEN_HAMLET_TYPE = "hamlet";
const GIVEN_HAMLET_LOCATION_WITH_TOWN = {
  display_name: "Display-Name-Sample",
  type: GIVEN_HAMLET_TYPE,
  addresstype: GIVEN_HAMLET_TYPE,
  class: "place",
  name: "Name-Sample",
  address: {
    country: "Country-Sample",
    state: "State-Sample",
    hamlet: "Hamlet-Sample",
    county: "County-Sample",
    town: "Town-Sample",
  },
};

const GIVEN_HAMLET_LOCATION_WITHOUT_TOWN = {
  display_name: "Display-Name-Sample",
  type: GIVEN_HAMLET_TYPE,
  addresstype: GIVEN_HAMLET_TYPE,
  class: "place",
  name: "Name-Sample",
  address: {
    country: "Country-Sample",
    state: "State-Sample",
    hamlet: "Hamlet-Sample",
    county: "County-Sample",
  },
};

describe("getNameFromExactLocation", () => {
  describe("given location is a concrete place of type village", () => {
    const given_concrete_place_location = {
      osm_type: "node",
      class: "place",
      type: "village",
      addresstype: "village",
      name: "Place-Sample",
      display_name: "Display-Name-Sample",
      address: {
        village: "Village-Sample",
        town: "Town-Sample",
        county: "County-Sample",
        state: "State-Sample",
        postcode: "ZIP-Sample",
        country: "Country-Sample",
      },
    };
    it("should return exact location", () => {
      const result = getDisplayLocationFromExactLocation(given_concrete_place_location);

      expect(result).toEqual({
        name: "Village-Sample, Town-Sample, Country-Sample",
        city: "Town-Sample",
        state: "State-Sample",
        country: "Country-Sample",
      });
    });
  });

  describe("given location is a concrete place of type amenity", () => {
    const given_concrete_place_location = {
      class: "amenity",
      type: "cafe",
      addresstype: "amenity",
      name: "Haus Windheim No.2",
      display_name: "Display-Name-Sample",
      address: {
        amenity: "Amenity-Sample",
        house_number: "House-Number-Sample",
        road: "Road-Sample",
        suburb: "Suburb-Sample",
        village: "Village-Sample",
        town: "Town-Sample",
        county: "County-Sample",
        state: "State-Sample",
        postcode: "ZIP-Sample",
        country: "Country-Sample",
      },
    };
    it("should return exact location", () => {
      const result = getDisplayLocationFromExactLocation(given_concrete_place_location);

      expect(result).toEqual({
        name: "Amenity-Sample, Road-Sample House-Number-Sample, Town-Sample, Country-Sample",
        city: "Town-Sample",
        state: "State-Sample",
        country: "Country-Sample",
      });
    });
  });

  describe("given exact location is a city", () => {
    it("should return exact location without duplicating the city name", () => {
      const givenCityLocation = {
        osm_type: "relation",
        class: "place",
        type: "city",
        addresstype: "city",
        name: "Name-Sample",
        display_name: "Display-Name-Sample",
        address: {
          city: "City-Sample",
          state: "State-Sample",
          county: "County-Sample",
          country: "Country-Sample",
        },
      };
      const result = getDisplayLocationFromExactLocation(givenCityLocation);
      expect(result).toEqual({
        name: "City-Sample, Country-Sample",
        city: "City-Sample",
        state: "State-Sample",
        country: "Country-Sample",
      });
    });
  });

  describe("given location is a concrete place of type hamlet", () => {
    describe("when town exists", () => {
      it("should return exact location with town", () => {
        const result = getDisplayLocationFromExactLocation(GIVEN_HAMLET_LOCATION_WITH_TOWN);
        expect(result).toEqual({
          name: "Hamlet-Sample, Town-Sample, Country-Sample",
          city: "Town-Sample",
          state: "State-Sample",
          country: "Country-Sample",
        });
      });
    });
    describe("when town does not exist", () => {
      it("should return exact location with county", () => {
        const result = getDisplayLocationFromExactLocation(GIVEN_HAMLET_LOCATION_WITHOUT_TOWN);
        expect(result).toEqual({
          city: "County-Sample", // NOT A CITY
          state: "State-Sample",
          country: "Country-Sample",
          name: "Hamlet-Sample, County-Sample, Country-Sample",
        });
      });
    });
  });
});

describe("getNameFromLocation", () => {
  it("should return custom name for manually added locations", () => {
    const location = {
      added_manually: true,
      name: "Custom Location",
      city: "Sample City",
      state: "Sample State",
      country: "Sample Country",
    };

    const result = getDisplayLocationFromLocation(location);

    expect(result).toEqual({
      name: "Custom Location",
      city: "Sample City",
      state: "Sample State",
      country: "Sample Country",
    });
  });

  it("should return display_name if address or country is not present", () => {
    const location = {
      display_name: "Dummy Location Name",
      address: null,
    };

    const result = getDisplayLocationFromLocation(location);

    expect(result).toEqual({
      city: "",
      country: "",
      name: "Dummy Location Name",
      state: "",
    });
  });

  it("should return country and display_name for country locations", () => {
    const location = {
      type: "administrative",
      address: { country: "India", country_code: "in" },
      display_name: "India",
    };

    const result = getDisplayLocationFromLocation(location);

    expect(result).toEqual({
      city: "",
      country: "India",
      name: "India",
      state: "",
    });
  });

  it("should return full parsed name for a generic location", () => {
    const location = {
      display_name: "Generic Location",
      addresstype: "county",
      type: "administrative",
      address: {
        city: "City-Sample", // TODO why was a city in this example? Was there a real example like that?
        state: "State-Sample",
        county: "County-Sample",
        country: "Country-Sample",
      },
    };

    const result = getDisplayLocationFromLocation(location);

    expect(result).toEqual({
      city: "City-Sample",
      state: "State-Sample",
      country: "Country-Sample",
      name: "City-Sample, Country-Sample",
    });
  });

  it("should override name with custom mapping when name is in CUSTOM_NAME_MAPPINGS", () => {
    const location = {
      display_name: "Scotland, United Kingdom",
      type: "administrative",
      addresstype: "state",
      name: "Scotland",
      address: {
        country: "United Kingdom",
        state: "Scotland",
        country_code: "gb",
      },
    };

    const result = getDisplayLocationFromLocation(location);

    expect(result.name).toBe("Scotland");
  });
  describe("given location type is a hamlet", () => {
    it("should return the city in the middle part in name when it exists", () => {
      const result = getDisplayLocationFromLocation(GIVEN_HAMLET_LOCATION_WITH_TOWN);
      expect(result).toEqual({
        city: "Hamlet-Sample", // TODO: is this a problem?
        state: "State-Sample",
        country: "Country-Sample",
        name: "Hamlet-Sample, Town-Sample, Country-Sample",
      });
    });
    it("should return the county in the middle part in name when town does not exist", () => {
      const result = getDisplayLocationFromLocation(GIVEN_HAMLET_LOCATION_WITHOUT_TOWN);
      expect(result).toEqual({
        city: "Hamlet-Sample",
        state: "State-Sample",
        country: "Country-Sample",
        name: "Hamlet-Sample, County-Sample, Country-Sample",
      });
    });
  });
});

// Results of the real LocationIQ autocomplete (proxy MODE_AUTOCOMPLETE): the
// place name sits in address.name / display_place, and whether a result is a
// concrete place is decided by the result, not by the form (spec §7.1).
describe("real autocomplete results", () => {
  const station = {
    source: "autocomplete",
    osm_id: "10",
    osm_type: "node",
    class: "railway",
    type: "station",
    lat: "51.3",
    lon: "9.4",
    display_place: "Kassel Hauptbahnhof",
    display_address: "Rainer-Dierichs-Platz 1, Kassel, Hessen, Germany",
    display_name: "Kassel Hauptbahnhof, Rainer-Dierichs-Platz 1, Kassel, Hessen, Germany",
    geojson: { type: "Point", coordinates: [9.4, 51.3] },
    address: {
      name: "Kassel Hauptbahnhof",
      road: "Rainer-Dierichs-Platz",
      house_number: "1",
      city: "Kassel",
      state: "Hessen",
      country: "Germany",
    },
  };
  const village = {
    source: "autocomplete",
    osm_id: "20",
    osm_type: "relation",
    class: "boundary",
    type: "administrative",
    lat: "51.2",
    lon: "9.5",
    display_place: "Fuldabrück",
    display_address: "Landkreis Kassel, Hessen, Germany",
    display_name: "Fuldabrück, Landkreis Kassel, Hessen, Germany",
    geojson: { type: null, coordinates: null },
    // normalizecity=1 puts the village into `city`.
    address: {
      name: "Fuldabrück",
      city: "Fuldabrück",
      county: "Landkreis Kassel",
      state: "Hessen",
      country: "Germany",
    },
  };

  it("treats places and administrative areas as areas, everything else as concrete", () => {
    expect(isConcretePlaceResult(village)).toBe(false);
    expect(isConcretePlaceResult({ class: "place", type: "city" })).toBe(false);
    expect(isConcretePlaceResult(station)).toBe(true);
    expect(isConcretePlaceResult({ class: "natural", type: "beach" })).toBe(true);
    expect(isConcretePlaceResult({ class: "global" })).toBe(false);
  });

  it("names a concrete place with venue, street, city and country", () => {
    expect(getAutocompleteSimpleName(station)).toBe(
      "Kassel Hauptbahnhof, Rainer-Dierichs-Platz 1, Kassel, Germany"
    );
  });

  it("names a village by the village, then its county", () => {
    expect(getAutocompleteSimpleName(village)).toBe("Fuldabrück, Landkreis Kassel, Germany");
  });

  // Address shapes as LocationIQ /autocomplete returns them (recorded 2026-11-30).
  const area = (type, address) => ({
    source: "autocomplete",
    class: "place",
    type,
    display_place: address.name,
    address,
  });

  it.each([
    [
      "a city without a `city` key (Erlangen)",
      {
        ...area("administrative", { name: "Erlangen", state: "Bayern", country: "Deutschland" }),
        class: "boundary",
      },
      "Erlangen, Bayern, Deutschland",
    ],
    [
      "a district",
      area("suburb", { name: "Kreuzberg", city: "Berlin", country: "Deutschland" }),
      "Kreuzberg, Berlin, Deutschland",
    ],
    [
      "a town",
      area("town", {
        name: "Herbolzheim",
        city: "Herbolzheim",
        county: "Landkreis Emmendingen",
        state: "Baden-Württemberg",
        country: "Deutschland",
      }),
      "Herbolzheim, Landkreis Emmendingen, Deutschland",
    ],
    [
      "a county",
      area("county", { name: "Landkreis Kassel", state: "Hessen", country: "Deutschland" }),
      "Landkreis Kassel, Hessen, Deutschland",
    ],
    ["a state", area("state", { name: "Bayern", country: "Deutschland" }), "Bayern, Deutschland"],
    ["a country", area("country", { name: "Deutschland", country: "Deutschland" }), "Deutschland"],
    [
      "a UK city (state shown as the country)",
      area("city", {
        name: "Perth",
        county: "Perth and Kinross",
        state: "Scotland",
        country: "United Kingdom",
        country_code: "gb",
      }),
      "Perth, Perth and Kinross, Scotland",
    ],
  ])("starts the name of %s with the chosen place", (_label, location, expected) => {
    expect(getAutocompleteSimpleName(location)).toBe(expected);
    expect(parseLocation(location).name).toBe(expected);
  });

  it("stores a chosen city as the city, and no city for a country", () => {
    const erlangen = area("city", { name: "Erlangen", state: "Bayern", country: "Deutschland" });
    expect(parseLocation(erlangen).city).toBe("Erlangen");
    const germany = area("country", { name: "Deutschland", country: "Deutschland" });
    expect(parseLocation(germany).city).toBe("");
  });

  it("parses a concrete place with place_name and exact_address, whatever the caller says", () => {
    const parsed = parseLocation(station, false);
    expect(parsed.place_name).toBe("Kassel Hauptbahnhof");
    expect(parsed.exact_address).toBe("Rainer-Dierichs-Platz 1");
    expect(parsed).not.toHaveProperty("is_exact_location");
  });

  it("parses an area without place_name / exact_address, and keeps the unresolved geometry", () => {
    const parsed = parseLocation(village, true);
    expect(parsed.place_name).toBe("");
    expect(parsed.exact_address).toBe("");
    expect(parsed.city).toBe("Fuldabrück");
    // type null tells the backend to fetch the real polygon before saving.
    expect(parsed.type).toBeNull();
    expect(parsed.geojson).toEqual({ type: null, coordinates: null });
    expect(parsed.osm_type).toBe("R");
  });

  it("returns an already parsed location unchanged", () => {
    const parsed = parseLocation(station);
    expect(parseLocation(parsed, true)).toBe(parsed);
  });
});
