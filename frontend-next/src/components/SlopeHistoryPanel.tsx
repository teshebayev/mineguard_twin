"use client";

import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { MetricCard } from "@/components/MetricCard";
import { useSeedSlopeDemoHistory, useSlopeHistory } from "@/hooks/queries";

// Risk thresholds must match cv_slope/risk_score.py risk_level_for().
const THRESHOLDS = [
  { value: 30, label: "medium", color: "#f59e0b" },
  { value: 60, label: "high", color: "#f97316" },
  { value: 80, label: "critical", color: "#ef4444" },
];

function formatTs(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return `${String(d.getDate()).padStart(2, "0")}.${String(
    d.getMonth() + 1
  ).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(
    d.getMinutes()
  ).padStart(2, "0")}`;
}

interface SlopeHistoryPanelProps {
  sectionId: string;
}

// Кейс 05: динамика риска секции и заблаговременный прогноз (часы-сутки).
export function SlopeHistoryPanel({ sectionId }: SlopeHistoryPanelProps) {
  const { data } = useSlopeHistory(sectionId);
  const seedDemo = useSeedSlopeDemoHistory();

  const history = data?.history ?? [];
  const trend = data?.trend;
  const chartData = history.map((h) => ({
    ts: formatTs(h.ts),
    risk_score: h.risk_score,
  }));

  const hoursToHigh = trend?.hours_to_high ?? null;
  const hoursToCritical = trend?.hours_to_critical ?? null;

  return (
    <Card>
      <CardHeader>
        <CardTitle>📈 Динамика риска секции {sectionId} и прогноз</CardTitle>
        <Button
          variant="outline"
          size="sm"
          onClick={() => seedDemo.mutate({ sectionId, hours: 72 })}
          disabled={seedDemo.isPending}
          title="Синтетический ряд «развивающаяся деформация» для демонстрации прогноза жюри (помечается source=demo)"
        >
          {seedDemo.isPending ? "Генерация..." : "🧪 Демо-история (72 ч)"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        {history.length === 0 ? (
          <div className="rounded-md border border-slate-800 bg-slate-900/50 p-4 text-xs text-slate-400">
            История секции пока пуста — каждый анализ кадра записывается
            автоматически. Для демонстрации прогноза нажмите
            «Демо-история (72 ч)».
          </div>
        ) : (
          <>
            <div style={{ height: 280 }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={chartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis dataKey="ts" stroke="#94a3b8" fontSize={10} minTickGap={40} />
                  <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0b0f19",
                      border: "1px solid #1f2937",
                      fontSize: 12,
                    }}
                  />
                  {THRESHOLDS.map((t) => (
                    <ReferenceLine
                      key={t.label}
                      y={t.value}
                      stroke={t.color}
                      strokeDasharray="4 4"
                      label={{
                        value: t.label,
                        position: "insideTopRight",
                        fill: t.color,
                        fontSize: 10,
                      }}
                    />
                  ))}
                  <Line
                    type="monotone"
                    dataKey="risk_score"
                    name="Risk score"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    dot={{ r: 2 }}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <MetricCard
                label="Тренд"
                value={`${trend?.status ?? "—"} (${
                  trend?.slope_points_per_hour ?? 0
                } балл/ч)`}
                accent={
                  (trend?.slope_points_per_hour ?? 0) > 0.5 ? "amber" : "sky"
                }
              />
              <MetricCard
                label="До уровня HIGH (60)"
                value={hoursToHigh !== null ? `~${hoursToHigh} ч` : "не прогнозируется"}
                accent={hoursToHigh !== null ? "amber" : "emerald"}
              />
              <MetricCard
                label="До уровня CRITICAL (80)"
                value={
                  hoursToCritical !== null
                    ? `~${hoursToCritical} ч`
                    : "не прогнозируется"
                }
                accent={hoursToCritical !== null ? "red" : "emerald"}
              />
            </div>

            {hoursToCritical !== null && hoursToCritical > 0 && (
              <div className="rounded-md border border-red-500 bg-red-500/15 p-3 text-sm text-red-300">
                ⚠️ <b>Заблаговременное предупреждение:</b> при текущей динамике
                деформаций участок {sectionId} достигнет критического уровня
                примерно через <b>{hoursToCritical} ч</b>. Рекомендуется
                внеплановая инструментальная съемка и подготовка объездного
                маршрута.
              </div>
            )}
            {hoursToCritical === 0 && (
              <div className="animate-pulse rounded-md border border-red-500 bg-red-500/20 p-3 text-sm font-bold text-red-300">
                🚨 Участок {sectionId} уже на критическом уровне.
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
