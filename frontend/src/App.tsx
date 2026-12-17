import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import Analysis from "./pages/Analysis";
import Dashboard from "./pages/Dashboard";
import Dependencies from "./pages/Dependencies";
import History from "./pages/History";
import Landing from "./pages/Landing";
import Recommendations from "./pages/Recommendations";
import Repository from "./pages/Repository";
import Results from "./pages/Results";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route element={<Layout />}>
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/repository" element={<Repository />} />
        <Route path="/analysis/:id?" element={<Analysis />} />
        <Route path="/dependencies/:id?" element={<Dependencies />} />
        <Route path="/results/:id?" element={<Results />} />
        <Route path="/recommendations/:id?" element={<Recommendations />} />
        <Route path="/history" element={<History />} />
        <Route path="*" element={<Dashboard />} />
      </Route>
    </Routes>
  );
}
