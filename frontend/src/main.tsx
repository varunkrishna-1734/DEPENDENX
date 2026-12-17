import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { RainProvider } from "./components/RainLayer";
import "./index.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <RainProvider>
        <App />
      </RainProvider>
    </BrowserRouter>
  </StrictMode>,
);
