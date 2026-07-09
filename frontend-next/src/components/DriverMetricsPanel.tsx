import { Badge } from "@/components/ui/badge";
import { MetricCard } from "@/components/MetricCard";
import type { DriverEyeState, YoloDetection } from "@/types/api";

function eyeStateClasses(state: DriverEyeState | undefined): string {
  if (state === "OPEN") return "text-emerald-400 border-emerald-500 bg-emerald-500/10";
  if (state === "CLOSED") return "text-red-400 border-red-500 bg-red-500/10";
  if (state === "PARTIALLY CLOSED")
    return "text-amber-400 border-amber-500 bg-amber-500/10";
  return "text-slate-400 border-slate-600 bg-slate-500/10";
}

// YOLO in-cabin detections (Кейс 12): phone/cigarette are violations,
// seatbelt presence is good, eye states are informational.
const YOLO_LABELS: Record<string, string> = {
  phone: "📱 Телефон",
  cigarette: "🚬 Сигарета",
  seatbelt: "✅ Ремень",
  open_eye: "👁 Глаза открыты",
  closed_eye: "😑 Глаза закрыты",
};

function yoloClasses(key: string): string {
  if (key === "phone" || key === "cigarette")
    return "text-red-400 border-red-500 bg-red-500/10";
  if (key === "seatbelt")
    return "text-emerald-400 border-emerald-500 bg-emerald-500/10";
  return "text-slate-300 border-slate-600 bg-slate-500/10";
}

interface DriverMetricsPanelProps {
  eyeState?: DriverEyeState;
  isYawning?: boolean;
  isDistracted?: boolean;
  gazeLabel?: string;
  smoothedEar?: number;
  mar?: number;
  perclos?: number;
  blinkRatePerMin?: number;
  microsleepDuration?: number;
  yoloDetections?: YoloDetection[];
}

export function DriverMetricsPanel({
  eyeState,
  isYawning,
  isDistracted,
  gazeLabel,
  smoothedEar,
  mar,
  perclos,
  blinkRatePerMin,
  microsleepDuration,
  yoloDetections,
}: DriverMetricsPanelProps) {
  const hasSeatbelt = yoloDetections?.some((d) => d.key === "seatbelt") ?? false;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge className={eyeStateClasses(eyeState)}>
          {eyeState ?? "N/A"}
        </Badge>
        <Badge
          className={
            isYawning
              ? "text-red-400 border-red-500 bg-red-500/10"
              : "text-emerald-400 border-emerald-500 bg-emerald-500/10"
          }
        >
          {isYawning ? "ЗЕВОТА" : "НОРМА"}
        </Badge>
        <Badge
          className={
            isDistracted
              ? "text-red-400 border-red-500 bg-red-500/10"
              : "text-emerald-400 border-emerald-500 bg-emerald-500/10"
          }
        >
          {isDistracted ? gazeLabel ?? "LOOKING AWAY" : "НА ДОРОГУ"}
        </Badge>
      </div>

      <div className="grid grid-cols-3 gap-3">
        <MetricCard
          label="Smoothed EAR"
          value={smoothedEar !== undefined ? smoothedEar.toFixed(3) : "—"}
          accent="sky"
        />
        <MetricCard
          label="MAR"
          value={mar !== undefined ? mar.toFixed(3) : "—"}
          accent="sky"
        />
        <MetricCard
          label="PERCLOS"
          value={perclos !== undefined ? perclos.toFixed(1) : "—"}
          unit="%"
          accent="amber"
        />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <MetricCard
          label="Моргания / мин"
          value={blinkRatePerMin !== undefined ? blinkRatePerMin : "—"}
          accent="sky"
        />
        <MetricCard
          label="Глаза закрыты"
          value={
            microsleepDuration !== undefined
              ? microsleepDuration.toFixed(1)
              : "—"
          }
          unit="с"
          accent={
            microsleepDuration !== undefined && microsleepDuration >= 1.5
              ? "red"
              : "sky"
          }
        />
      </div>

      <div>
        <div className="mb-1.5 text-[11px] uppercase tracking-wide text-slate-400">
          YOLO-детекция нарушений (driver_dms)
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {yoloDetections && yoloDetections.length > 0 ? (
            yoloDetections.map((d, i) => (
              <Badge key={`${d.key}-${i}`} className={yoloClasses(d.key)}>
                {YOLO_LABELS[d.key] ?? d.key} {(d.conf * 100).toFixed(0)}%
              </Badge>
            ))
          ) : (
            <span className="text-xs text-slate-500">
              объекты не обнаружены
            </span>
          )}
          {yoloDetections && yoloDetections.length > 0 && !hasSeatbelt && (
            <Badge className="text-amber-400 border-amber-500 bg-amber-500/10">
              ⚠️ Ремень не виден
            </Badge>
          )}
        </div>
      </div>
    </div>
  );
}
