"use client";

import { useMemo } from "react";
import {
  Area,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ComposedChart,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MetricCard } from "@/components/MetricCard";
import { useEnergySummary } from "@/hooks/queries";

// Mirrors app/pages/07_energy.py: stage keys come from
// simulation/openmines_adapter.py stage_fuel accumulators.
const STAGE_LABELS: Record<string, string> = {
  loading: "Погрузка",
  haul: "Гружёный ход",
  empty: "Порожний ход",
  unload: "Разгрузка",
  idle: "Простой",
  stopped: "Остановки (риск)",
};
const STAGE_COLORS: Record<string, string> = {
  loading: "#38bdf8",
  haul: "#f59e0b",
  empty: "#a3e635",
  unload: "#c084fc",
  idle: "#94a3b8",
  stopped: "#ef4444",
};

const TOOLTIP_STYLE = {
  backgroundColor: "#0b0f19",
  border: "1px solid #1f2937",
  fontSize: 12,
};

export default function EnergyPage() {
  const { data, isLoading, isError } = useEnergySummary();

  const stageData = useMemo(() => {
    if (!data?.stage_fuel_l) return [];
    return Object.keys(STAGE_LABELS)
      .filter((k) => (data.stage_fuel_l?.[k] ?? 0) > 0)
      .map((k) => ({
        key: k,
        label: STAGE_LABELS[k],
        fuel: data.stage_fuel_l?.[k] ?? 0,
        minutes: data.stage_time_min?.[k] ?? 0,
      }));
  }, [data?.stage_fuel_l, data?.stage_time_min]);

  const truckData = useMemo(() => {
    if (!data?.truck_fuel_l) return [];
    const anomalyIds = new Set(
      (data.anomalies ?? []).map((a) => a.equipment_id)
    );
    return Object.keys(data.truck_fuel_l)
      .sort()
      .map((t) => ({
        truck: t,
        fuel: data.truck_fuel_l?.[t] ?? 0,
        isAnomaly: anomalyIds.has(t),
      }));
  }, [data?.truck_fuel_l, data?.anomalies]);

  const fleetMean = useMemo(() => {
    if (truckData.length === 0) return 0;
    return truckData.reduce((s, t) => s + t.fuel, 0) / truckData.length;
  }, [truckData]);

  const timelineData = useMemo(() => {
    if (!data?.timeline) return [];
    const peakTicks = new Set((data.peaks ?? []).map((p) => p.tick));
    return data.timeline.map((t) => ({
      tick: t.tick,
      fuel: t.fuel_l,
      peak: peakTicks.has(t.tick) ? t.fuel_l : null,
    }));
  }, [data?.timeline, data?.peaks]);

  return (
    <div className="space-y-4 p-4">
      <div>
        <h1 className="text-lg font-bold text-sky-400">
          ⚡ Энергомониторинг по переделам
        </h1>
        <p className="text-xs text-slate-400">
          Мониторинг энергопотребления горнотранспортного комплекса по
          производственным переделам (погрузка, гружёный ход, порожний ход,
          разгрузка, простой), выявление пиковых нагрузок и аномалий
          перерасхода по каждой машине. Данные считаются энергетическим слоем
          цифрового двойника на каждом тике симуляции (Кейс 11).
        </p>
      </div>

      {isLoading && (
        <div className="rounded-md border border-slate-800 bg-slate-900/50 p-4 text-xs text-slate-400">
          Загрузка данных энергетического слоя...
        </div>
      )}
      {isError && (
        <div className="rounded-md border border-red-700 bg-red-500/10 p-4 text-xs text-red-300">
          Бэкенд недоступен — запустите FastAPI на :8000.
        </div>
      )}
      {data && !data.available && (
        <div className="rounded-md border border-sky-800 bg-sky-500/10 p-4 text-xs text-sky-300">
          ℹ️ {data.reason ?? "Нет данных"} — энергетический слой накапливает
          статистику по мере работы симуляции (страница Simulation).
        </div>
      )}

      {data?.available && (
        <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
            <MetricCard
              label="Топливо всего"
              value={(data.total_fuel_l ?? 0).toFixed(1)}
              unit="л"
              accent="sky"
            />
            <MetricCard
              label="Энергия"
              value={(data.energy_kwh ?? 0).toFixed(0)}
              unit="кВт·ч"
              accent="sky"
            />
            <MetricCard
              label="CO₂"
              value={(data.co2_kg ?? 0).toFixed(0)}
              unit="кг"
              accent="amber"
            />
            <MetricCard
              label="Удельный расход"
              value={
                data.fuel_per_ton != null ? data.fuel_per_ton.toFixed(3) : "—"
              }
              unit={data.fuel_per_ton != null ? "л/т" : undefined}
              accent="emerald"
            />
            <MetricCard
              label={`Доля простоя (${(data.idle_fuel_l ?? 0).toFixed(1)} л впустую)`}
              value={(data.idle_share_pct ?? 0).toFixed(1)}
              unit="%"
              accent={(data.idle_share_pct ?? 0) > 20 ? "red" : "amber"}
            />
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Расход по переделам</CardTitle>
              </CardHeader>
              <CardContent style={{ height: 320 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={stageData}
                    layout="vertical"
                    margin={{ left: 20, right: 70 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                    <XAxis
                      type="number"
                      stroke="#94a3b8"
                      fontSize={11}
                      label={{
                        value: "Топливо, л",
                        position: "insideBottom",
                        offset: -2,
                        fill: "#94a3b8",
                        fontSize: 11,
                      }}
                    />
                    <YAxis
                      type="category"
                      dataKey="label"
                      width={120}
                      stroke="#94a3b8"
                      fontSize={11}
                    />
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      formatter={(value, _name, item) => [
                        `${Number(value ?? 0).toFixed(1)} л · ${Number(
                          (item?.payload as { minutes?: number })?.minutes ?? 0
                        ).toFixed(0)} маш-мин`,
                        "Расход",
                      ]}
                    />
                    <Bar dataKey="fuel" name="Топливо, л" radius={[0, 3, 3, 0]}>
                      {stageData.map((d) => (
                        <Cell key={d.key} fill={STAGE_COLORS[d.key]} />
                      ))}
                      <LabelList
                        dataKey="fuel"
                        position="right"
                        fill="#94a3b8"
                        fontSize={11}
                        formatter={(v: unknown) => `${Number(v ?? 0).toFixed(1)} л`}
                      />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Расход по машинам</CardTitle>
              </CardHeader>
              <CardContent style={{ height: 320 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={truckData} margin={{ top: 20 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                    <XAxis dataKey="truck" stroke="#94a3b8" fontSize={11} />
                    <YAxis
                      stroke="#94a3b8"
                      fontSize={11}
                      label={{
                        value: "Топливо, л",
                        angle: -90,
                        position: "insideLeft",
                        fill: "#94a3b8",
                        fontSize: 11,
                      }}
                    />
                    <Tooltip
                      contentStyle={TOOLTIP_STYLE}
                      formatter={(value) => [
                        `${Number(value ?? 0).toFixed(1)} л`,
                        "Расход",
                      ]}
                    />
                    <ReferenceLine
                      y={fleetMean}
                      stroke="#94a3b8"
                      strokeDasharray="4 4"
                      label={{
                        value: "среднее по парку",
                        position: "insideTopRight",
                        fill: "#94a3b8",
                        fontSize: 10,
                      }}
                    />
                    <Bar dataKey="fuel" name="Топливо, л" radius={[3, 3, 0, 0]}>
                      {truckData.map((d) => (
                        <Cell
                          key={d.truck}
                          fill={d.isAnomaly ? "#ef4444" : "#38bdf8"}
                        />
                      ))}
                      <LabelList
                        dataKey="fuel"
                        position="top"
                        fill="#94a3b8"
                        fontSize={11}
                        formatter={(v: unknown) => Number(v ?? 0).toFixed(1)}
                      />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Нагрузка по времени и пиковые значения</CardTitle>
            </CardHeader>
            <CardContent style={{ height: 300 }}>
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={timelineData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis
                    dataKey="tick"
                    stroke="#94a3b8"
                    fontSize={11}
                    label={{
                      value: "Тик симуляции (мин)",
                      position: "insideBottom",
                      offset: -2,
                      fill: "#94a3b8",
                      fontSize: 11,
                    }}
                  />
                  <YAxis
                    stroke="#94a3b8"
                    fontSize={11}
                    label={{
                      value: "Топливо, л/тик",
                      angle: -90,
                      position: "insideLeft",
                      fill: "#94a3b8",
                      fontSize: 11,
                    }}
                  />
                  <Tooltip contentStyle={TOOLTIP_STYLE} />
                  <Area
                    type="monotone"
                    dataKey="fuel"
                    name="Расход за тик"
                    stroke="#38bdf8"
                    strokeWidth={2}
                    fill="rgba(56,189,248,0.15)"
                  />
                  <Scatter
                    dataKey="peak"
                    name="Пиковая нагрузка"
                    fill="#ef4444"
                    shape="triangle"
                  />
                </ComposedChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>
          {(data.peaks?.length ?? 0) > 0 && (
            <div className="text-xs text-slate-400">
              🔺 Выявлено {data.peaks?.length} пиков (&gt; среднее + 1.5σ) —
              кандидаты на сглаживание графика погрузки/диспетчеризации.
            </div>
          )}

          <Card>
            <CardHeader>
              <CardTitle>Аномалии перерасхода</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {(data.anomalies?.length ?? 0) > 0 ? (
                data.anomalies?.map((a) => (
                  <div
                    key={a.equipment_id}
                    className="rounded-md border border-amber-600 bg-amber-500/10 p-3 text-sm text-amber-300"
                  >
                    🚛 <b>{a.equipment_id}</b>: {a.fuel_l.toFixed(1)} л — на{" "}
                    <b>+{a.pct_above_mean}%</b> выше среднего по парку.{" "}
                    {a.recommendation}
                  </div>
                ))
              ) : (
                <div className="rounded-md border border-emerald-700 bg-emerald-500/10 p-3 text-sm text-emerald-300">
                  ✅ Перерасхода не выявлено: все машины в пределах +15% от
                  среднего по парку.
                </div>
              )}
            </CardContent>
          </Card>

          <div className="text-xs text-slate-500">
            Тик симуляции: {data.tick} · Добыто: {data.produced_tons} т ·
            Кейс 11: раннее выявление перерасхода и пиковых нагрузок,
            показатели на единицу выпуска.
          </div>
        </>
      )}
    </div>
  );
}
