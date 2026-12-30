import type { MetadataRoute } from "next";

import { SITE_NAME } from "@/lib/config";

/** Lets people add the dashboard to their Home Screen. iPhones need that for
 * notifications. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: SITE_NAME,
    short_name: SITE_NAME,
    start_url: "/dashboard",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#096c6c",
    icons: [192, 512].map((size) => ({
      src: `/icon-${size}.png`,
      sizes: `${size}x${size}`,
      type: "image/png",
    })),
  };
}
