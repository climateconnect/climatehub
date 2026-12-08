import { apiRequest, getLocalePrefix } from "./apiOperations";
import { GetServerSidePropsContext } from "next";
import { getHubData } from "./getHubData";
import { LocaleType } from "../../src/types";
import { getParentHubSlug } from "./hubSlug";

/**
 * Factory that creates a `getServerSideProps` function for a static hub landing page.
 * If the hub data cannot be fetched the user is redirected to the hub's browse page.
 */
export function createHubLandingPageServerSideProps(hubUrl: string) {
  return async (ctx: GetServerSidePropsContext) => {
    const locale = ctx.locale;
    const hubData = await getHubData(hubUrl, locale as LocaleType);

    if (!hubData) {
      const localePrefix = getLocalePrefix(locale ?? "en");
      return {
        redirect: {
          destination: `${localePrefix}/hubs/${hubUrl}/browse`,
          permanent: false,
        },
      };
    }

    return { props: { hubData } };
  };
}

export function extractHubUrlsFromContext(ctx: GetServerSidePropsContext) {
  const hubUrl = ctx.query.hubUrl;
  const subHub = ctx.query.subHub;

  if (!subHub) {
    return { hubUrl, subHub: undefined };
  }

  return { hubUrl, subHub: hubUrl + "_" + subHub };
}

const firstValue = (value) => (Array.isArray(value) ? value[0] : value);

/**
 * Resolves the active hub from the route query (path `hubUrl` preferred,
 * `?hub=` fallback).
 *
 * - `hubUrl`: the (parent) hub slug. It identifies the hub for navigation,
 *   branding and `?hub=` links, so on sub-hub pages it is the parent hub.
 * - `browseHubSlug`: the slug the browse data is scoped to, i.e. the composed
 *   sub-hub slug (e.g. "perth_energy") on sub-hub pages.
 * - `subHubSegment`: the sub-hub path segment (e.g. "energy"), if any.
 */
export function getHubSlugsFromQuery(
  query
): { hubUrl?: string; browseHubSlug?: string; subHubSegment?: string } {
  const slug = firstValue(query.hubUrl) || firstValue(query.hub);
  if (!slug) return {};
  const subHubSegment = query.hubUrl ? firstValue(query.subHub) : undefined;
  if (subHubSegment) {
    return { hubUrl: slug, browseHubSlug: slug + "_" + subHubSegment, subHubSegment };
  }
  // A `?hub=` link may still carry a sub-hub slug (links created before the
  // parent hub was used for `?hub=`); outside the hub routes only the parent matters.
  const hubUrl = getParentHubSlug(slug);
  return { hubUrl, browseHubSlug: hubUrl };
}

export async function getAllHubs(locale: any, just_sector_hubs?: boolean) {
  const url = just_sector_hubs ? `/api/sector_hubs/` : `/api/hubs/`;
  try {
    const resp = await apiRequest({
      method: "get",
      url: url,
      locale: locale,
    });

    return resp.data.results;
  } catch (err: any) {
    if (err.response && err.response.data)
      console.log("Error in getHubData: " + err.response.data.detail);
    console.log(err);
    return null;
  }
}
