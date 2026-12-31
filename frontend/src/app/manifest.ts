import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "GoalGullak",
    short_name: "GoalGullak",
    description: "A robot that works out how to reach your savings goals.",
    start_url: "/home",
    display: "standalone",
    background_color: "#dcebca",
    theme_color: "#dcebca",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
  };
}
