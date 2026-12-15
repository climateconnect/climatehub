import { HubData } from "../../src/types";

// A hub with importance 0 is not launched yet. Sub-hubs of such a hub are hidden too.
export default function isHiddenHub(hubData?: HubData | null): boolean {
  if (!hubData) return false;
  return hubData.importance === 0 || hubData.parent_hub?.importance === 0;
}
