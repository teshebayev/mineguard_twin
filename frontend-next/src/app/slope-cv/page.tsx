"use client";

import { useMemo, useRef, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select } from "@/components/ui/select";
import { MetricCard } from "@/components/MetricCard";
import { SlopeHistoryPanel } from "@/components/SlopeHistoryPanel";
import { useAnalyzeSlope } from "@/hooks/queries";
import { analyzeSlopeFrame } from "@/lib/api";

// Mirrors cv_slope/detect_slope.py SECTION_ROUTES (section -> route binding).
const SECTION_ROUTES: Record<string, string> = {
  "SLOPE-NORTH-01": "ROUTE-01",
  "SLOPE-NORTH-02": "ROUTE-02",
  "SLOPE-SOUTH-01": "ROUTE-03",
  "SLOPE-WEST-01": "ROUTE-04",
};

// Mirrors cv_slope/risk_score.py: 7-component weighted formula (ТЗ §7.5).
const COMPONENT_LABELS: Record<string, string> = {
  crack_score: "Трещины (25%)",
  rockfall_score: "Осыпи / камни (20%)",
  road_damage_score: "Повреждение дороги (15%)",
  dangerous_edge_score: "Близость к дороге (15%)",
  wet_zone_score: "Влажные зоны (10%)",
  change_detection_score: "Изменение vs эталон (10%)",
  traffic_exposure_score: "Трафик техники (5%)",
};
const COMPONENT_WEIGHTS: Record<string, number> = {
  crack_score: 0.25,
  rockfall_score: 0.2,
  road_damage_score: 0.15,
  dangerous_edge_score: 0.15,
  wet_zone_score: 0.1,
  change_detection_score: 0.1,
  traffic_exposure_score: 0.05,
};

function riskBadgeClasses(level: string | undefined): string {
  if (level === "critical" || level === "high")
    return "text-red-400 border-red-500 bg-red-500/10";
  if (level === "medium") return "text-amber-400 border-amber-500 bg-amber-500/10";
  return "text-emerald-400 border-emerald-500 bg-emerald-500/10";
}

export default function SlopeCvPage() {
  const [sectionId, setSectionId] = useState("SLOPE-NORTH-02");
  const [frame, setFrame] = useState<string | null>(null);
  const [frameName, setFrameName] = useState<string | null>(null);
  const [useReference, setUseReference] = useState(true);
  const [referenceNotice, setReferenceNotice] = useState<string | null>(null);
  const [savingReference, setSavingReference] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const analyze = useAnalyzeSlope();
  const result = analyze.data;
  const routeId = SECTION_ROUTES[sectionId];

  const handleFile = (file: File | undefined) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      setFrame(reader.result as string);
      setFrameName(file.name);
      analyze.reset();
      setReferenceNotice(null);
    };
    reader.readAsDataURL(file);
  };

  const handleAnalyze = () => {
    if (!frame) return;
    analyze.mutate({
      section_id: sectionId,
      image: frame,
      use_reference: useReference,
    });
  };

  const handleSaveReference = async () => {
    if (!frame) return;
    setSavingReference(true);
    try {
      await analyzeSlopeFrame({
        section_id: sectionId,
        image: frame,
        save_reference: true,
      });
      setReferenceNotice(
        `Эталон секции ${sectionId} сохранен — следующие кадры будут сравниваться с ним.`
      );
    } catch {
      setReferenceNotice("Не удалось сохранить эталон — проверьте бэкенд.");
    } finally {
      setSavingReference(false);
    }
  };

  const componentData = useMemo(() => {
    if (!result?.components) return [];
    return Object.keys(COMPONENT_LABELS).map((key) => {
      const value = result.components?.[key] ?? 0;
      return {
        key,
        label: COMPONENT_LABELS[key],
        value,
        contribution:
          Math.round(value * COMPONENT_WEIGHTS[key] * 100 * 10) / 10,
      };
    });
  }, [result?.components]);

  const detected = useMemo(() => {
    if (!result?.detections) return [];
    return Array.from(new Set(result.detections.map((d) => d.class))).sort();
  }, [result?.detections]);

  return (
    <div className="space-y-4 p-4">
      <div>
        <h1 className="text-lg font-bold text-sky-400">
          🪨 Slope &amp; Road CV Monitor
        </h1>
        <p className="text-xs text-slate-400">
          Модуль компьютерного зрения для обнаружения геологических рисков:
          трещины, осыпи, повреждения дороги, влажные зоны и изменения
          относительно эталонного кадра. Риск-скор считается по взвешенной
          формуле из 7 компонентов (ТЗ §7.5) — детерминированно и объяснимо.
          Каждый анализ записывается в историю секции для заблаговременного
          прогноза (Кейс 05).
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>📍 Секция борта и кадр</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap items-end gap-4">
            <div>
              <div className="mb-1 text-[11px] uppercase tracking-wide text-slate-400">
                Участок наблюдения
              </div>
              <Select
                value={sectionId}
                onChange={(e) => {
                  setSectionId(e.target.value);
                  analyze.reset();
                  setReferenceNotice(null);
                }}
              >
                {Object.keys(SECTION_ROUTES).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </Select>
            </div>
            <div className="pb-1 text-xs text-slate-400">
              Привязан к маршруту:{" "}
              <span className="font-semibold text-sky-300">{routeId}</span>
            </div>
            <label className="flex items-center gap-2 pb-1 text-xs text-slate-300">
              <input
                type="checkbox"
                checked={useReference}
                onChange={(e) => setUseReference(e.target.checked)}
                className="accent-sky-500"
              />
              Сравнивать с эталоном
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/jpeg,image/png"
              className="hidden"
              onChange={(e) => handleFile(e.target.files?.[0])}
            />
            <Button
              variant="outline"
              onClick={() => fileInputRef.current?.click()}
            >
              📷 Загрузить кадр с камеры борта
            </Button>
            {frameName && (
              <span className="text-xs text-slate-400">{frameName}</span>
            )}
            <Button
              variant="primary"
              onClick={handleAnalyze}
              disabled={!frame || analyze.isPending}
            >
              {analyze.isPending ? "Анализ..." : "🔍 Анализировать кадр"}
            </Button>
            <Button
              variant="outline"
              onClick={handleSaveReference}
              disabled={!frame || savingReference}
            >
              {savingReference
                ? "Сохранение..."
                : `💾 Сохранить как эталон ${sectionId}`}
            </Button>
          </div>

          {referenceNotice && (
            <div className="rounded-md border border-emerald-700 bg-emerald-500/10 p-2 text-xs text-emerald-300">
              {referenceNotice}
            </div>
          )}
          {analyze.isError && (
            <div className="rounded-md border border-red-700 bg-red-500/10 p-2 text-xs text-red-300">
              Ошибка анализа: {(analyze.error as Error)?.message ?? "бэкенд недоступен"}
            </div>
          )}
        </CardContent>
      </Card>

      {(frame || result?.annotated_image) && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Исходный кадр с камеры</CardTitle>
            </CardHeader>
            <CardContent>
              {frame ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={frame}
                  alt="Исходный кадр"
                  className="w-full rounded-md border border-slate-800"
                />
              ) : (
                <div className="text-xs text-slate-500">Кадр не загружен</div>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Результат обработки CV-моделью</CardTitle>
            </CardHeader>
            <CardContent>
              {result?.annotated_image ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={result.annotated_image}
                  alt="Аннотированный кадр"
                  className="w-full rounded-md border border-slate-800"
                />
              ) : (
                <div className="flex aspect-[4/3] w-full items-center justify-center rounded-md border border-slate-800 bg-slate-900/50 text-xs text-slate-500">
                  {analyze.isPending
                    ? "Обработка кадра..."
                    : "Нажмите «Анализировать кадр»"}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {result?.risk_score !== undefined && (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <MetricCard
              label="Risk Score (уровень угрозы)"
              value={`${result.risk_score} / 100`}
              accent={
                result.risk_score >= 60
                  ? "red"
                  : result.risk_score >= 30
                  ? "amber"
                  : "emerald"
              }
            />
            <Card>
              <CardContent className="flex flex-col items-center justify-center gap-1 py-4">
                <Badge className={riskBadgeClasses(result.risk_level)}>
                  {(result.risk_level ?? "low").toUpperCase()}
                </Badge>
                <div className="text-[11px] uppercase tracking-wide text-slate-400">
                  Категория риска
                </div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="py-4 text-center">
                <div className="text-sm text-slate-200">
                  {detected.length > 0 ? detected.join(", ") : "не обнаружено"}
                </div>
                <div className="mt-1 text-[11px] uppercase tracking-wide text-slate-400">
                  Найденные аномалии
                </div>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Разбивка риск-скора по компонентам</CardTitle>
            </CardHeader>
            <CardContent style={{ height: 320 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={componentData}
                  layout="vertical"
                  margin={{ left: 30, right: 60 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1f2937" />
                  <XAxis
                    type="number"
                    domain={[0, 27]}
                    stroke="#94a3b8"
                    fontSize={11}
                    label={{
                      value: "Вклад в итоговый скор (баллы из 100)",
                      position: "insideBottom",
                      offset: -2,
                      fill: "#94a3b8",
                      fontSize: 11,
                    }}
                  />
                  <YAxis
                    type="category"
                    dataKey="label"
                    width={170}
                    stroke="#94a3b8"
                    fontSize={11}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0b0f19",
                      border: "1px solid #1f2937",
                      fontSize: 12,
                    }}
                  />
                  <Bar dataKey="contribution" name="Вклад, баллы" radius={[0, 3, 3, 0]}>
                    {componentData.map((d) => (
                      <Cell
                        key={d.key}
                        fill={
                          d.value > 0.6
                            ? "#ef4444"
                            : d.value > 0.3
                            ? "#f59e0b"
                            : "#38bdf8"
                        }
                      />
                    ))}
                    <LabelList
                      dataKey="contribution"
                      position="right"
                      fill="#94a3b8"
                      fontSize={11}
                      formatter={(v: unknown) => `${v} б.`}
                    />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          {result.risk_score > 30 ? (
            <div className="rounded-md border border-red-500 bg-red-500/15 p-3 text-sm text-red-300">
              ⚠️ Slope CV зафиксировал опасные деформации борта на участке{" "}
              {sectionId}.{" "}
              {result.event
                ? `Событие ${result.event.event_id} создано — маршрут ${
                    result.route_id ?? routeId
                  } получил риск в цифровом двойнике.`
                : "Событие создается автоматически при риске выше low."}
            </div>
          ) : (
            <div className="rounded-md border border-emerald-700 bg-emerald-500/10 p-3 text-sm text-emerald-300">
              ✅ Участок борта карьера стабилен. Опасных деформаций не выявлено.
            </div>
          )}
        </>
      )}

      <SlopeHistoryPanel sectionId={sectionId} />
    </div>
  );
}
