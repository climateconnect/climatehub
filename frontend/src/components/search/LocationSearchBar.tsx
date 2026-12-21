import { FormHelperText, TextField, TextFieldProps, Typography } from "@mui/material";
import Autocomplete from "@mui/material/Autocomplete";
import { styled } from "@mui/material/styles";
import ErrorOutlineIcon from "@mui/icons-material/ErrorOutline";
import axios from "axios";
import { debounce } from "lodash";
import React, {
  Fragment,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import Cookies from "universal-cookie";
import { apiRequest } from "../../../public/lib/apiOperations";
import {
  getAutocompleteSimpleName,
  getDisplayLocationFromLocation,
  getDisplayLocationFromExactLocation,
  isAutocompleteResult,
  isExactLocation,
  parseLocation,
} from "../../../public/lib/locationOperations";
import getTexts from "../../../public/texts/texts";
import UserContext from "../context/UserContext";
import { HubContext } from "../context/HubContext";
import { useFeatureToggles } from "../featureToggle";
import { getLocaleHeader } from "../../utils/locationUtils";

// Fast-first, then backing-off poll schedule (ms) for GET /api/location_autocomplete/
// while it's returning 202 (pending). Keeps the common, uncontended case snappy
// (first re-poll at 250ms) while not hammering the server if a lookup is queued.
// Sums to ~6.75s of waiting between requests before giving up; see
// doc/spec/20260720_1400_locationiq_rate_limited_queue_design.md.
const AUTOCOMPLETE_POLL_SCHEDULE_MS = [250, 500, 1000, 1000, 1000, 1000, 1000, 1000];

// Input debounce, per provider path. The two are deliberately different.
//
// Through the backend proxy, a keystroke is cheap: hot prefixes are answered
// from the Redis cache, identical in-flight queries are coalesced onto one
// sentinel, and whatever is left is rate-limited before it reaches an upstream
// API. 400ms is what makes the suggestions feel live.
//
// Calling Nominatim directly from the browser has none of that — every
// debounced keystroke is a real request to OSM, whose usage policy is 1 req/s.
// So the toggle-off path keeps master's 1000ms rather than inheriting a value
// that was only safe because of infrastructure it doesn't go through.
const PROXY_DEBOUNCE_MS = 400;
const DIRECT_NOMINATIM_DEBOUNCE_MS = 1000;

const AdditionalInfosField = styled(TextField)(({ theme }) => ({
  width: "100%",
  marginTop: theme.spacing(2),
}));

// "Outside the hub" info text: styled like a field's helper text (the
// "subtitle" under form fields), led by a small "!" as a very light warning.
const OutsideHubInfo = styled(FormHelperText)(({ theme }) => ({
  display: "flex",
  alignItems: "flex-start",
  gap: theme.spacing(0.5),
  marginLeft: theme.spacing(1.75),
  marginRight: theme.spacing(1.75),
}));

// Centred on the first text line, also when the text wraps: the icon box is
// exactly one line tall (the helper text's unitless line height, in em), and
// the 1em-wide SVG glyph is centred vertically inside it.
const OutsideHubInfoIcon = styled(ErrorOutlineIcon)(({ theme }) => ({
  fontSize: "1em",
  width: "1em",
  height: `${Number(theme.typography.caption.lineHeight) || 1.66}em`,
  flexShrink: 0,
  color: "inherit",
}));

/**
 * How a hub affects the location search (spec §3):
 * - "filter": hub browse/event filters. In a location hub the search is
 *   restricted to the hub area, in the Perth hub to the UK.
 * - "entity": create/edit of projects, events, ideas, organizations. Never
 *   restricted to a location hub's area (Perth: UK only); shows an info text
 *   when the chosen location is outside the location hub.
 * - "personal": signup, edit profile. No restriction at all.
 */
export type LocationContext = "filter" | "entity" | "personal";

/** The saved entity an edit page shows, for the info text on page load. */
export type LocationCoverageEntity = {
  type: "project" | "organization";
  slug: string;
};

const LOCATION_HUB_TYPE = "location hub";

//Hubs whose location search is restricted to a whole country (spec §3.2).
const HUB_COUNTRY_RESTRICTIONS = {
  perth: "gb",
};

type Props = {
  label?: any;
  required?: boolean;
  helperText?: string;
  error?: boolean;
  inputClassName?;
  smallInput?;
  onSelect?;
  className?;
  value?;
  initialValue?;
  onChange?;
  open?;
  handleSetOpen?;
  locationInputRef?;
  textFieldClassName?;
  disabled?;
  enableExactLocation?: boolean;
  additionalInfoText?: string;
  onChangeAdditionalInfoText?;
  enableAdditionalInfo?: boolean;
  hideHelperText?: boolean;
  locationContext?: LocationContext;
  coverageEntity?: LocationCoverageEntity;
  color?: TextFieldProps["color"];
  // Optional minimum width (px) of the options dropdown. By default it is as
  // wide as the input; in narrow places (e.g. the event calendar sidebar) a
  // wider dropdown keeps the place names from wrapping. It is aligned with
  // the input's left edge and extends to the right.
  popperMinWidth?: number;
};

export default function LocationSearchBar({
  label,
  required,
  helperText,
  error,
  inputClassName,
  smallInput,
  onSelect,
  className,
  value,
  initialValue,
  onChange,
  open,
  handleSetOpen,
  locationInputRef,
  textFieldClassName,
  disabled,
  enableExactLocation,
  additionalInfoText,
  onChangeAdditionalInfoText,
  enableAdditionalInfo,
  locationContext = "personal",
  coverageEntity,
  color,
  popperMinWidth,
}: Props) {
  const { locale, hubUrl } = useContext(UserContext);
  const { hubData } = useContext(HubContext);
  const { isEnabled, isLoading: togglesLoading } = useFeatureToggles();
  // Fallback false: the backend proxy path (Redis cache + Celery lookup queue +
  // LocationIQ) is opt-in. If the toggle can't be read we use the direct
  // Nominatim call that ran on master for years.
  // See doc/spec/20260804_1202_locationiq_feature_toggle_and_result_caching.md.
  const useAutocompleteProxy = isEnabled("LOCATIONIQ_AUTOCOMPLETE", false);
  // Real LocationIQ /autocomplete (two-line options, no client-side filtering,
  // hub handling by locationContext). Only meaningful on the proxy path.
  // See doc/spec/20261124_1205_issue_2245_locationiq_real_autocomplete.md.
  const useRealAutocomplete =
    useAutocompleteProxy && isEnabled("LOCATIONIQ_REAL_AUTOCOMPLETE", false);
  // A sub-hub inherits its parent's country restriction, e.g. perth_energy is
  // restricted to the UK like perth (see countryRestriction below). Only read
  // from hubData once it belongs to the current hub.
  const parentHubSlug = hubData?.url_slug === hubUrl ? hubData?.parent_hub?.url_slug : undefined;
  const inheritsParentCountryRestriction =
    !HUB_COUNTRY_RESTRICTIONS[hubUrl] && !!HUB_COUNTRY_RESTRICTIONS[parentHubSlug];
  // The hub named in the "outside the hub" info text. Normally the current
  // (sub-)hub, but the Perth sub-hubs are named after the hub whose area they
  // share: "Perth & Kinross", not "Energy".
  const hubName =
    (inheritsParentCountryRestriction ? hubData?.parent_hub?.name : hubData?.name) || hubUrl;
  const texts = getTexts({ page: "filter_and_search", locale: locale, hubName: hubName });
  // A location hub, or a sub-hub of one: its lists only show entities inside
  // the hub area (the backend decides the details).
  const isInLocationHub =
    !!hubUrl &&
    (hubData?.hub_type === LOCATION_HUB_TYPE ||
      hubData?.parent_hub?.hub_type === LOCATION_HUB_TYPE);
  const getValue = (newValue, inputValue) => {
    if (!newValue) {
      return inputValue ? inputValue : "";
    } else if (typeof newValue === "object") {
      if (isAutocompleteResult(newValue)) {
        return newValue.simple_name ?? getAutocompleteSimpleName(newValue) ?? "";
      } else if (enableExactLocation) {
        return getDisplayLocationFromExactLocation(newValue).name ?? "";
      } else {
        return newValue.simple_name ?? newValue.name ?? "";
      }
    } else {
      return newValue;
    }
  };

  const [options, setOptions] = useState<any[]>([]);
  // If no 'open' prop is passed to the component, the component handles its 'open' state with this internal state
  const [uncontrolledOpen, setUncontrolledOpen] = useState(false);
  const [searchValue, setSearchValue] = useState("");
  const [inputValue, setInputValue] = useState(getValue(value ? value : initialValue, ""));
  useEffect(
    function () {
      if (inputValue?.length > 0 && value?.length === 0) {
        setInputValue("");
        setSearchValue("");
        setOptions([]);
      }
    },
    [value]
  );
  const [loading, setLoading] = useState(false);
  const debounceMs = useAutocompleteProxy ? PROXY_DEBOUNCE_MS : DIRECT_NOMINATIM_DEBOUNCE_MS;
  const setSearchValueDebounced = useMemo(
    () => debounce((value: string) => setSearchValue(value), debounceMs),
    [debounceMs]
  );
  // Cancel the outgoing debounced call when the wait changes (the toggle
  // resolved) and on unmount, so a pending timer can't fire against a stale
  // interval or after the component is gone. In practice the toggle resolves at
  // app mount, before anyone has typed three characters.
  useEffect(() => () => setSearchValueDebounced.cancel(), [setSearchValueDebounced]);
  //For some locations the official name differs from the "word of mouth name".
  //If people type in the "word of mouth name" we will instead look for the official name
  const ALIAS_FOR_SEARCH = {
    perthshire: "Perth and Kinross",
  };

  // Hub handling of the real autocomplete (spec §3). Only hub filters send
  // `hub`, so create/edit and personal forms are never limited to a hub area.
  const sendsHubParam = useRealAutocomplete && locationContext === "filter" && !!hubUrl;
  // Perth's UK restriction: filters and entity forms. On the legacy paths it
  // applies everywhere, as it always did (and only for the exact slug).
  const countryRestriction = !useRealAutocomplete
    ? HUB_COUNTRY_RESTRICTIONS[hubUrl]
    : locationContext === "personal"
    ? undefined
    : HUB_COUNTRY_RESTRICTIONS[hubUrl] ?? HUB_COUNTRY_RESTRICTIONS[parentHubSlug];
  // "Global" isn't offered while the search is restricted to an area.
  const isRestrictedSearch = (sendsHubParam && isInLocationHub) || !!countryRestriction;

  useEffect(() => {
    let active = true;
    let pollTimeoutId: ReturnType<typeof setTimeout> | undefined;

    const sleep = (ms: number) =>
      new Promise<void>((resolve) => {
        pollTimeoutId = setTimeout(resolve, ms);
      });

    const globalOption = {
      simple_name: "Global",
      name: "Global",
      type: "global",
      added_manually: "true",
      city: "",
      country: "Global",
      state: "",
      place_id: 1,
      osm_id: -1,
      osm_type: "relation",
      class: "global",
      osm_class: "global",
      osm_class_type: "global",
      lon: -1,
      lat: -1,
    };

    const toOption = (option, simpleName: string) => ({
      ...option,
      // Nominatim returns "class" but our app uses "osm_class" consistently.
      // Same with "type" and "osm_class_type".
      osm_class: option.osm_class ?? option.class,
      osm_class_type: option.osm_class_type ?? option.type,
      simple_name: simpleName,
      key: `${option.osm_id || "na"}-${option.osm_type}-${
        option.osm_class ?? option.class ?? "na"
      }`,
    });

    /**
     * Real autocomplete results: shown as they come, in upstream order. No
     * importance/class filtering and no name-based de-duplication — LocationIQ
     * already matched by prefix, excluded unwanted types and deduped.
     */
    const processAutocompleteData = (rawData) => {
      const data = [...rawData];
      if (!isRestrictedSearch && "global".includes(searchValue.toLowerCase())) {
        data.push(globalOption);
      }
      setOptions(data.map((option) => toOption(option, getAutocompleteSimpleName(option))));
      setLoading(false);
    };

    const processResponseData = (rawData) => {
      if (!active) return;
      // Render by what the backend sent, not only by our own view of the
      // toggle: a stale toggle state must not run autocomplete results through
      // the legacy filters (or the other way round).
      if (rawData.some(isAutocompleteResult) || (useRealAutocomplete && rawData.length === 0)) {
        processAutocompleteData(rawData);
        return;
      }
      const bannedClasses = [
        "tourism",
        "railway",
        "waterway",
        "natural",
        "shop",
        "leisure",
        "amenity",
        "highway",
        "aeroway",
        "historic",
      ];
      const additionalOptions = [globalOption];
      const bannedTypes = [
        "claimed_administrative",
        "isolated_dwelling",
        "croft",
        "construction",
        "postcode",
      ];
      const minimumImportance = {
        exactAddresses: 0.25,
        places: 0.5,
      };
      const filteredData = rawData.filter((o) => {
        return (
          (isExactLocation(o)
            ? o.importance > minimumImportance.exactAddresses
            : o.importance > minimumImportance.places) &&
          (enableExactLocation || !bannedClasses.includes(o.class)) &&
          !bannedTypes.includes(o.type)
        );
      });
      const data =
        filteredData.length > 0
          ? filteredData
          : rawData.slice(0, 2).filter((o) => {
              return enableExactLocation || !bannedClasses.includes(o.class);
            });
      for (const option of additionalOptions) {
        if (option.simple_name.toLowerCase().includes(searchValue.toLowerCase())) {
          data.push(option);
        }
      }

      const getSimpleName = (location, enableExactLocation: boolean = false): string => {
        if (!enableExactLocation) {
          return getDisplayLocationFromLocation(location).name;
        }

        return getDisplayLocationFromExactLocation(location).name;
      };

      const options = data.map((option) =>
        toOption(option, getSimpleName(option, enableExactLocation))
      );
      setOptions(getOptionsWithoutRedundancies(options));
      setLoading(false);
    };

    // Both provider paths resolve the same search term, so the alias lookup and
    // the hub country restriction live here rather than being duplicated.
    const getSearchParam = () =>
      ALIAS_FOR_SEARCH[searchValue.toLowerCase()]
        ? ALIAS_FOR_SEARCH[searchValue.toLowerCase()]
        : searchValue;

    const getCountryRestriction = () => countryRestriction;

    /**
     * LOCATIONIQ_AUTOCOMPLETE off: call Nominatim straight from the browser,
     * exactly as master does. Requests come from each user's own IP rather than
     * being funnelled through one server address, which is what OSM's usage
     * policy expects.
     */
    const fetchDirectFromNominatim = async () => {
      let url = `https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(
        getSearchParam()
      )}&format=json&addressdetails=1&polygon_geojson=1&polygon_threshold=0.001`;
      const countrycodes = getCountryRestriction();
      if (countrycodes) {
        url += "&countrycodes=" + countrycodes;
      }
      try {
        const response = await axios.get(url, { headers: getLocaleHeader(locale) });
        // Fire-and-forget: count this Nominatim request for rate monitoring.
        // Placed after the call so we only track successful API usage, and
        // deliberately *before* the `active` check: a fast typist supersedes
        // several in-flight requests per word, and every one of them really
        // did hit Nominatim. Skipping those would under-report the upstream
        // volume this whole migration is being judged on.
        apiRequest({ method: "post", url: "/api/autocomplete_request_count/" }).catch(() => {});
        // processResponseData checks `active` itself before touching state.
        processResponseData(response.data);
      } catch {
        if (active) setLoading(false);
      }
    };

    /**
     * LOCATIONIQ_AUTOCOMPLETE on: go through the backend proxy, which answers
     * from its Redis cache or queues a rate-limited LocationIQ lookup and
     * replies 202 until the result is ready.
     */
    const fetchViaProxy = async () => {
      let url = `/api/location_autocomplete/?q=${encodeURIComponent(getSearchParam())}`;
      const countrycodes = getCountryRestriction();
      if (countrycodes) {
        url += "&countrycodes=" + countrycodes;
      }
      if (useRealAutocomplete) {
        // Names in the language the user has selected, not the browser's.
        url += "&accept-language=" + encodeURIComponent(locale);
        if (sendsHubParam) {
          url += "&hub=" + encodeURIComponent(hubUrl);
        }
      }

      let attempt = 0;
      while (active) {
        try {
          const response = await apiRequest({ method: "get", url, locale });
          if (!active) return;
          if (response.status === 202) {
            if (attempt >= AUTOCOMPLETE_POLL_SCHEDULE_MS.length) {
              // Gave up waiting — leave whatever's currently shown (likely
              // nothing, since options were cleared on this keystroke) and
              // stop the spinner rather than hanging indefinitely.
              setLoading(false);
              return;
            }
            await sleep(AUTOCOMPLETE_POLL_SCHEDULE_MS[attempt]);
            attempt += 1;
            continue;
          }
          processResponseData(response.data);
          return;
        } catch (error: any) {
          const responseStatus = error?.response?.status;
          if (responseStatus === 429 || responseStatus === 503) {
            // Transient "busy, try again" signal — not a real failure, so
            // don't surface an error to the user, just stop this attempt.
            if (active) setLoading(false);
            return;
          }
          if (active) setLoading(false);
          return;
        }
      }
    };

    // While the toggles are still loading we fire nothing and keep the spinner:
    // they resolve at app mount and the input is debounced, so this is
    // near-unreachable, but sending the very first query to the wrong provider
    // would be worse than waiting one more render.
    if (!searchValue) {
      setOptions([]);
    } else if (!togglesLoading) {
      if (useAutocompleteProxy) {
        fetchViaProxy();
      } else {
        fetchDirectFromNominatim();
      }
    }

    return () => {
      active = false;
      if (pollTimeoutId) clearTimeout(pollTimeoutId);
    };
  }, [
    searchValue,
    locale,
    hubUrl,
    useAutocompleteProxy,
    togglesLoading,
    useRealAutocomplete,
    sendsHubParam,
    countryRestriction,
    isRestrictedSearch,
  ]);

  const getOptionsWithoutRedundancies = (options) => {
    //For the classes_without_hierarchy we simply return the first element if there is a redundancy
    const classes_without_hierarchy = ["highway"];
    //If any of these types apply we want the types to trump each other in this order instead of just taking the first element
    const type_hierarchy = ["administrative", "county", "political"];
    //e.g. don't display both a city and a county if their names are identical
    return options.filter((cur) => {
      for (const o of options) {
        if (cur !== o && cur.simple_name === o.simple_name) {
          //if the elements are both a class without hierarchy, filter out every element but the first one
          if (
            classes_without_hierarchy.includes(cur.class) &&
            o.class === cur.class &&
            o !== options.find((e) => e.class === cur.class)
          ) {
            return false;
          }
          //if the elements are part of the type hierarchy, filter out every element but the strongest
          if (
            type_hierarchy.indexOf(cur.type) > -1 &&
            type_hierarchy.indexOf(o.type) < type_hierarchy.indexOf(cur.type)
          ) {
            return false;
          }
        }
      }
      return true;
    });
  };

  // ---- "Outside the hub" info text (spec §3.3) -------------------------
  // Only in create/edit forms opened from a location hub; never on view pages
  // (they don't render this component) and never for a disabled field.
  const coverageEnabled =
    useRealAutocomplete && locationContext === "entity" && isInLocationHub && !disabled;
  const [isOutsideHub, setIsOutsideHub] = useState(false);
  // Answers for an earlier selection must not overwrite a later one.
  const coverageRequestId = useRef(0);
  const outsideHubInfoId = useId();

  const clearCoverage = useCallback(() => {
    coverageRequestId.current += 1;
    setIsOutsideHub(false);
  }, []);

  const checkCoverage = useCallback(
    async (payload) => {
      coverageRequestId.current += 1;
      const requestId = coverageRequestId.current;
      setIsOutsideHub(false);
      try {
        const response = await apiRequest({
          method: "post",
          url: `/api/hubs/${encodeURIComponent(hubUrl)}/location_coverage/`,
          payload: payload,
          token: new Cookies().get("auth_token"),
          locale: locale,
        });
        if (requestId !== coverageRequestId.current) return;
        setIsOutsideHub(!!response?.data?.applies && response?.data?.covered === false);
      } catch (e) {
        // Purely informational: on failure show nothing rather than an error.
        if (requestId === coverageRequestId.current) setIsOutsideHub(false);
        console.warn("Could not check whether the location is inside the hub", e);
      }
    },
    [hubUrl, locale]
  );

  // On mount (e.g. an edit page, or returning to a step of the share flow):
  // check the location that is already chosen.
  useEffect(() => {
    if (!coverageEnabled) return;
    const initial = value ?? initialValue;
    if (initial && typeof initial === "object" && (initial.osm_id || initial.added_manually)) {
      checkCoverage(parseLocation(initial));
    } else if (coverageEntity?.slug && typeof initial === "string" && initial) {
      // Edit APIs only return the saved location's name; let the backend look
      // the location up from the entity.
      checkCoverage({ entity_type: coverageEntity.type, entity_slug: coverageEntity.slug });
    }
    // Only for the location present when the form opens; later selections
    // are checked in handleChange.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [coverageEnabled, coverageEntity?.type, coverageEntity?.slug]);

  useEffect(() => {
    if (value === "") clearCoverage();
  }, [value, clearCoverage]);

  const handleClose = () => {
    setOpen(false);
  };

  const setOpen = (newOpenValue) => {
    if (open === undefined) setUncontrolledOpen(newOpenValue);
    else handleSetOpen(newOpenValue);
  };

  const renderSearchOption = (props, option) => {
    const { key, ...optionProps } = props;
    // Real autocomplete: the place on the first line, its context (district,
    // state, country) on the second, so same-named places can be told apart.
    if (isAutocompleteResult(option)) {
      return (
        <li key={option.key ?? key} {...optionProps}>
          <div>
            <Typography component="span" variant="body1" display="block">
              {option.display_place || option.simple_name}
            </Typography>
            {option.display_address && (
              <Typography component="span" variant="body2" color="text.secondary" display="block">
                {option.display_address}
              </Typography>
            )}
          </div>
        </li>
      );
    }
    return (
      <li key={option.key ?? key} {...optionProps}>
        {option.simple_name}
      </li>
    );
  };

  const handleInputChange = (event) => {
    // The chosen location is being replaced, so its info text no longer applies.
    clearCoverage();
    if (!loading) setLoading(true);
    if (options?.length > 0) setOptions([]);
    if ((event.target.value || event.target.value === "") && onChange) {
      onChange(event.target.value);
    }
    setInputValue(event.target.value);
    if (event.target.value.length >= 3) {
      setSearchValueDebounced(event.target.value);
    } else {
      setSearchValueDebounced.cancel();
      setOptions([]);
      setLoading(false);
    }
  };

  // Options are the location objects themselves, so selecting one of two
  // same-named places selects exactly that one (not the first with that name).
  const handleChange = (event, selected, reason) => {
    if (reason === "selectOption" && selected) {
      setInputValue(selected.simple_name);
      if (onSelect) {
        onSelect(selected);
      }
      if (coverageEnabled) {
        checkCoverage(parseLocation(selected));
      }
    }
  };

  const getOptionLabel = (option) =>
    typeof option === "string" ? option : option?.simple_name ?? "";

  const isOptionEqualToValue = (option, selected) => option?.key === selected?.key;

  const handleGetOptionDisabled = (/*option*/) => {
    return false;
  };

  const handleFilterOptions = (options) => {
    return options;
  };

  const handleChangeAdditionalInfoText = (e) => {
    onChangeAdditionalInfoText(e.target.value);
  };

  return (
    <div className={className}>
      <Autocomplete
        className={inputClassName}
        open={open === undefined ? uncontrolledOpen : open}
        onOpen={() => {
          setOpen(true);
        }}
        handleHomeEndKeys
        disableClearable
        loading={loading}
        onClose={handleClose}
        onChange={handleChange}
        options={options}
        getOptionLabel={getOptionLabel}
        isOptionEqualToValue={isOptionEqualToValue}
        inputValue={getValue(value, inputValue)}
        filterOptions={handleFilterOptions}
        getOptionDisabled={handleGetOptionDisabled}
        renderOption={renderSearchOption}
        disabled={disabled}
        noOptionsText={!searchValue && !inputValue ? texts.start_typing + "..." : texts.no_options}
        slotProps={
          popperMinWidth
            ? { popper: { placement: "bottom-start", sx: { minWidth: popperMinWidth } } }
            : undefined
        }
        renderInput={(params) => (
          <TextField
            {...params}
            label={label}
            required={required}
            error={error}
            variant="outlined"
            onChange={handleInputChange}
            helperText={helperText}
            size={smallInput && "small"}
            inputRef={locationInputRef}
            // @ts-ignore - contrast is a custom color defined in theme
            color={color || "contrast"}
            InputProps={{
              ...params.InputProps,
              endAdornment: <Fragment>{params.InputProps.endAdornment}</Fragment>,
              className: `${textFieldClassName}`,
            }}
            inputProps={{
              ...params.inputProps,
              "aria-describedby":
                [params.inputProps?.["aria-describedby"], isOutsideHub ? outsideHubInfoId : null]
                  .filter(Boolean)
                  .join(" ") || undefined,
            }}
          />
        )}
      />
      {isOutsideHub && (
        <OutsideHubInfo id={outsideHubInfoId} data-testid="location-outside-hub-info">
          <OutsideHubInfoIcon aria-hidden="true" />
          <span>{texts.location_outside_hub_info}</span>
        </OutsideHubInfo>
      )}
      {enableAdditionalInfo && (
        <AdditionalInfosField
          label={texts.additional_infos_for_location}
          // @ts-ignore - contrast is a custom color defined in theme
          color={color || "contrast"}
          value={additionalInfoText ?? ""}
          onChange={handleChangeAdditionalInfoText}
        />
      )}
    </div>
  );
}
