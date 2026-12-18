import React from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import ErrorBoundary from "./components/ErrorBoundary";
import { installStaleChunkReload } from "./lib/chunkReload";
import { initConnectivity } from "./lib/connectivity";
import { initPwa } from "./lib/pwa";
import { initNotify } from "./lib/notify";
import "./index.css";


installStaleChunkReload();
initConnectivity();
initPwa();
initNotify();

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
