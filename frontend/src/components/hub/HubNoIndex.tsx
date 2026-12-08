import React from "react";
import Head from "next/head";
import isHiddenHub from "../../../public/lib/isHiddenHub";
import { HubData } from "../../types";

// Keeps search engines from indexing pages of hubs that are not launched yet
export default function HubNoIndex({ hubData }: { hubData?: HubData | null }) {
  if (!isHiddenHub(hubData)) return null;
  return (
    <Head>
      <meta name="robots" content="noindex" key="robots" />
    </Head>
  );
}
