import { useEffect, useState } from "react";
import { api, ApiError } from "../services/api";
import type { AnalysisResult } from "../types";

/** Loads an analysis by id, or the most recent one when no id is in the URL. */
export function useAnalysis(id?: string) {
  const [data, setData] = useState<AnalysisResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    (id ? api.analysis(id) : api.latest())
      .then((d) => !cancelled && setData(d))
      .catch((e: unknown) => {
        if (cancelled) return;
        setData(null);
        setError(e instanceof ApiError && e.status === 404 ? "No analysis found yet. Start one from the Repository page." : String((e as Error).message ?? e));
      })
      .finally(() => !cancelled && setLoading(false));
    return () => {
      cancelled = true;
    };
  }, [id]);

  return { data, error, loading };
}
