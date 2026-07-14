"use client";

import { useQuery } from "@tanstack/react-query";
import { BrainCircuit, Database, RefreshCw, ServerCog } from "lucide-react";
import { api } from "@/src/lib/api-client";

function formatMetricName(name: string): string {
  return name
    .replaceAll("_", " ")
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function formatMetricValue(value: number): string {
  if (Number.isInteger(value)) return value.toLocaleString();
  return value.toFixed(4).replace(/0+$/, "").replace(/\.$/, "");
}

interface RecommendationStatusCardProps {
  enabled: boolean;
}

export function RecommendationStatusCard({
  enabled,
}: RecommendationStatusCardProps) {
  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ["admin", "recommendations", "status"],
    queryFn: api.recommendations.status,
    enabled,
    refetchInterval: 60_000,
  });

  const metrics = Object.entries(data?.metrics ?? {}).filter(
    (entry): entry is [string, number] => typeof entry[1] === "number",
  );

  return (
    <section className="bg-white dark:bg-gray-900 rounded-xl border border-gray-100 dark:border-gray-800 p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-violet-50 dark:bg-violet-900/20 p-2.5">
            <BrainCircuit className="h-5 w-5 text-violet-600 dark:text-violet-400" />
          </div>
          <div>
            <h2 className="font-semibold text-gray-900 dark:text-white">
              Recommendation Engine
            </h2>
            <p className="mt-0.5 text-sm text-gray-500 dark:text-gray-400">
              Live serving source and the latest offline training metrics.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          aria-label="Refresh recommendation model status"
          className="rounded-lg border border-gray-200 dark:border-gray-700 p-2 text-gray-500 hover:text-violet-600 disabled:opacity-50"
        >
          <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
        </button>
      </div>

      {isLoading ? (
        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4 animate-pulse">
          {Array.from({ length: 4 }).map((_, index) => (
            <div
              key={index}
              className="h-20 rounded-xl bg-gray-100 dark:bg-gray-800"
            />
          ))}
        </div>
      ) : error ? (
        <div className="mt-5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700 dark:border-red-900 dark:bg-red-900/20 dark:text-red-300">
          Could not read the recommendation model status. The storefront will
          continue using the backend fallback strategy.
        </div>
      ) : (
        <>
          <div className="mt-5 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <StatusValue
              label="Readiness"
              value={data?.ready ? "Ready" : "Fallback only"}
              icon={<ServerCog className="h-4 w-4" />}
            />
            <StatusValue
              label="Serving source"
              value={data?.source ?? "unknown"}
              icon={<Database className="h-4 w-4" />}
            />
            <StatusValue
              label="Active version"
              value={data?.active_version ?? "Not trained"}
              icon={<BrainCircuit className="h-4 w-4" />}
            />
          </div>

          {data?.generated_at && (
            <p className="mt-3 text-xs text-gray-500 dark:text-gray-400">
              Generated {new Date(data.generated_at).toLocaleString()}
            </p>
          )}

          {metrics.length > 0 && (
            <div className="mt-5 border-t border-gray-100 pt-4 dark:border-gray-800">
              <p className="mb-3 text-xs font-semibold uppercase tracking-wide text-gray-500">
                Training metrics
              </p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {metrics.slice(0, 8).map(([name, value]) => (
                  <div
                    key={name}
                    className="rounded-xl bg-gray-50 p-3 dark:bg-gray-800/70"
                  >
                    <p className="text-xs text-gray-500 dark:text-gray-400">
                      {formatMetricName(name)}
                    </p>
                    <p className="mt-1 font-semibold text-gray-900 dark:text-white">
                      {formatMetricValue(value)}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

function StatusValue({
  label,
  value,
  icon,
}: {
  label: string;
  value: string;
  icon: React.ReactNode;
}) {
  return (
    <div className="rounded-xl bg-gray-50 p-4 dark:bg-gray-800/70">
      <div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
        {icon}
        {label}
      </div>
      <p className="mt-2 truncate text-sm font-semibold capitalize text-gray-900 dark:text-white">
        {value.replaceAll("_", " ")}
      </p>
    </div>
  );
}
