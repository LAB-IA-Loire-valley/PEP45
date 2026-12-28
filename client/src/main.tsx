import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { Workspace } from "./Workspace";
import "./styles/styles.css";
import "./styles/editor.css";
import "./styles/libraries.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Workspace />
  </StrictMode>,
);
