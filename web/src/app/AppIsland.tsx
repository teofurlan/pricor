import { StrictMode } from "react";
import { App } from "../App";

/** The whole React app, mounted by `pages/app.astro` as a client-only island. */
export function AppIsland() {
  return (
    <StrictMode>
      <App />
    </StrictMode>
  );
}
