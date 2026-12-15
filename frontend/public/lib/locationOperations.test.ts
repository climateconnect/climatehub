import {
  getAutocompleteSimpleName,
  getDisplayLocationFromExactLocation,
  getDisplayLocationFromLocation,
  getVenueNameWithoutStreet,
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

  it("doesn't repeat the street of an address without a name of its own", () => {
    // A building:* address result: LocationIQ puts the street into address.name.
    const address = {
      source: "autocomplete",
      osm_id: "509398905",
      osm_type: "way",
      class: "building",
      type: "yes",
      lat: "49.83",
      lon: "8.45",
      display_place: "Rathausstraße",
      display_address: "1b, Allmendfeld, Gernsheim, Hessen, Deutschland",
      geojson: { type: null, coordinates: null },
      address: {
        name: "Rathausstraße",
        road: "Rathausstraße",
        house_number: "1b",
        city: "Allmendfeld",
        state: "Hessen",
        country: "Deutschland",
      },
    };
    expect(getAutocompleteSimpleName(address)).toBe("Rathausstraße 1b, Allmendfeld, Deutschland");
    const parsed = parseLocation(address);
    expect(parsed.name).toBe("Rathausstraße 1b, Allmendfeld, Deutschland");
    expect(parsed.place_name).toBe("");
    expect(parsed.exact_address).toBe("Rathausstraße 1b");
  });

  it("keeps a venue name that only starts like its street", () => {
    expect(getVenueNameWithoutStreet("Haus", "Haus am See 3")).toBe("Haus");
    expect(getVenueNameWithoutStreet("Café X", "Hauptstraße 1")).toBe("Café X");
    expect(getVenueNameWithoutStreet("Hauptstraße", "Hauptstraße")).toBe("");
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

  describe("postcode areas", () => {
    // LocationIQ /autocomplete answers for "76726" and "Germersheim" (recorded
    // 2026-12-14, accept-language=de): two different OSM relations for the
    // same area. The postcode one has the number as display_place / name.
    const germersheimPostcode = {
      source: "autocomplete",
      osm_id: "907189",
      osm_type: "relation",
      class: "place",
      type: "postcode",
      lat: "49.21373116",
      lon: "8.37169507",
      display_name:
        "76726, Germersheim, Landkreis Germersheim, Rheinland-Pfalz, 76726, Deutschland",
      display_place: "76726",
      display_address: "Germersheim, Landkreis Germersheim, Rheinland-Pfalz, Deutschland",
      geojson: { type: null, coordinates: null },
      address: {
        name: "76726",
        city: "Germersheim",
        county: "Landkreis Germersheim",
        state: "Rheinland-Pfalz",
        postcode: "76726",
        country: "Deutschland",
        country_code: "de",
      },
    };
    const germersheimTown = {
      source: "autocomplete",
      osm_id: "904763",
      osm_type: "relation",
      class: "place",
      type: "town",
      lat: "49.2222749",
      lon: "8.36659",
      display_name: "Germersheim, Landkreis Germersheim, Rheinland-Pfalz, Deutschland",
      display_place: "Germersheim",
      display_address: "Landkreis Germersheim, Rheinland-Pfalz, Deutschland",
      geojson: { type: null, coordinates: null },
      address: {
        name: "Germersheim",
        county: "Landkreis Germersheim",
        state: "Rheinland-Pfalz",
        country: "Deutschland",
        country_code: "de",
        city: "Germersheim",
      },
    };

    it("names a postcode after its town, exactly like the town itself", () => {
      const expected = "Germersheim, Landkreis Germersheim, Deutschland";
      expect(getAutocompleteSimpleName(germersheimPostcode)).toBe(expected);
      expect(getAutocompleteSimpleName(germersheimTown)).toBe(expected);

      const fromPostcode = parseLocation(germersheimPostcode);
      const fromTown = parseLocation(germersheimTown);
      for (const field of ["name", "city", "state", "country"]) {
        expect(fromPostcode[field]).toBe(fromTown[field]);
      }
      expect(fromPostcode.city).toBe("Germersheim");
      // It's still the postcode area that is saved (its own OSM object).
      expect(fromPostcode.osm_id).toBe("907189");
      expect(fromPostcode.osm_class_type).toBe("postcode");
    });

    it("also works after the option was prepared for the dropdown (osm_class_type)", () => {
      const option = { ...germersheimPostcode, type: undefined, osm_class_type: "postcode" };
      expect(getAutocompleteSimpleName(option)).toBe(
        "Germersheim, Landkreis Germersheim, Deutschland"
      );
    });

    it("falls back to the next larger unit when a postcode has no town", () => {
      // "76726" in Mexico: no city, only the municipality as county.
      const mexico = area("postcode", {
        name: "76726",
        county: "Pedro Escobedo",
        state: "Querétaro",
        postcode: "76726",
        country: "Mexiko",
        country_code: "mx",
      });
      expect(getAutocompleteSimpleName(mexico)).toBe("Pedro Escobedo, Querétaro, Mexiko");
      expect(parseLocation(mexico).city).toBe("Pedro Escobedo");
    });

    it("keeps the postcode only if the result has no place at all", () => {
      const bare = area("postcode", { name: "12345", postcode: "12345", country: "Deutschland" });
      expect(getAutocompleteSimpleName(bare)).toBe("12345, Deutschland");
    });
  });

  describe("districts", () => {
    // LocationIQ /autocomplete answers (recorded 2026-12-14, accept-language=de).
    const koeln = { city: "Köln", state: "Nordrhein-Westfalen", country: "Deutschland" };
    const postcode50858 = area("postcode", {
      name: "50858",
      suburb: "Junkersdorf",
      ...koeln,
      postcode: "50858",
      country_code: "de",
    });
    const postcode51107 = area("postcode", {
      name: "51107",
      suburb: "Rath/Heumar",
      ...koeln,
      postcode: "51107",
      country_code: "de",
    });
    const junkersdorf = area("suburb", { name: "Junkersdorf", ...koeln, country_code: "de" });
    const rathHeumar = {
      ...area("administrative", { name: "Rath/Heumar", ...koeln, country_code: "de" }),
      class: "boundary",
    };

    it.each([
      ["the postcode 50858", postcode50858, "Junkersdorf"],
      ["the district Junkersdorf", junkersdorf, "Junkersdorf"],
      ["the postcode 51107", postcode51107, "Rath/Heumar"],
      ["the district Rath/Heumar", rathHeumar, "Rath/Heumar"],
    ])("names %s 'district, city, state, country'", (_label, location, district) => {
      const expected = `${district}, Köln, Nordrhein-Westfalen, Deutschland`;
      expect(getAutocompleteSimpleName(location)).toBe(expected);
      const parsed = parseLocation(location);
      expect(parsed.name).toBe(expected);
      expect(parsed.city).toBe(district);
      expect(parsed.state).toBe("Nordrhein-Westfalen");
    });

    it("doesn't repeat a state that is the city itself (Berlin)", () => {
      const kreuzberg = area("suburb", {
        name: "Kreuzberg",
        city: "Berlin",
        state: "Berlin",
        country: "Deutschland",
      });
      expect(getAutocompleteSimpleName(kreuzberg)).toBe("Kreuzberg, Berlin, Deutschland");
    });

    it("doesn't repeat a state that is already the last part (UK)", () => {
      const leith = area("suburb", {
        name: "Leith",
        city: "Edinburgh",
        state: "Scotland",
        country: "United Kingdom",
        country_code: "gb",
      });
      expect(getAutocompleteSimpleName(leith)).toBe("Leith, Edinburgh, Scotland");
    });

    it("keeps three parts for a place that isn't inside another city or town", () => {
      // Germersheim's postcode has no district: named after the town itself.
      const germersheim = area("postcode", {
        name: "76726",
        city: "Germersheim",
        county: "Landkreis Germersheim",
        state: "Rheinland-Pfalz",
        country: "Deutschland",
      });
      expect(getAutocompleteSimpleName(germersheim)).toBe(
        "Germersheim, Landkreis Germersheim, Deutschland"
      );
    });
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
