"use client";

import { PerceptionState } from "@/lib/ws";

const MOOD_COLORS: Record<string, string> = {
  euphoric: "#22c55e",
  excited: "#4ade80",
  engaged: "#4f8fff",
  neutral: "#8888aa",
  bored: "#f97316",
  leaving: "#ef4444",
};

const MOOD_EMOJI: Record<string, string> = {
  euphoric: "🔥",
  excited: "⚡",
  engaged: "🎵",
  neutral: "😐",
  bored: "😴",
  leaving: "🚪",
};

export default function CrowdMeter({ perception }: { perception: PerceptionState }) {
  const energy = perception.crowd_energy;
  const mood = perception.mood || "neutral";
  const moodColor = MOOD_COLORS[mood] || MOOD_COLORS.neutral;
  const trajectory = perception.gemini_energy_trajectory;

  return (
    <div className="rounded-xl p-4 border border-[#2a2a3e] bg-[#14141f]">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-xs font-bold text-[#8888aa] uppercase tracking-wider">
          Crowd Energy
        </h3>
        <div className="flex items-center gap-2">
          <span
            className="text-xs px-2 py-0.5 rounded font-medium"
            style={{ backgroundColor: moodColor + "22", color: moodColor }}
          >
            {MOOD_EMOJI[mood]} {mood}
          </span>
          {trajectory && (
            <span className="text-xs text-[#8888aa]">
              {trajectory === "up" ? "↑" : trajectory === "down" ? "↓" : "→"}
            </span>
          )}
        </div>
      </div>

      {/* Main Energy Gauge */}
      <div className="relative mb-3">
        <div className="flex items-center gap-3">
          <div className="text-3xl font-bold tabular-nums" style={{ color: moodColor }}>
            {Math.round(energy)}
          </div>
          <div className="flex-1">
            <div className="w-full h-3 bg-[#2a2a3e] rounded-full overflow-hidden">
              <div
                className="h-full rounded-full transition-all duration-500"
                style={{
                  width: `${energy}%`,
                  background: `linear-gradient(90deg, #4f8fff, ${moodColor})`,
                }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Sub-signals */}
      <div className="grid grid-cols-3 gap-2 text-xs">
        <div className="bg-[#1a1a2e] rounded p-2">
          <div className="text-[#8888aa] mb-1">Visual</div>
          <div className="font-mono">{perception.energy_visual.toFixed(0)}</div>
        </div>
        <div className="bg-[#1a1a2e] rounded p-2">
          <div className="text-[#8888aa] mb-1">Audio</div>
          <div className="font-mono">{perception.energy_audio.toFixed(0)}</div>
        </div>
        <div className="bg-[#1a1a2e] rounded p-2">
          <div className="text-[#8888aa] mb-1">Gemini</div>
          <div className="font-mono">{perception.energy_gemini.toFixed(0)}</div>
        </div>
      </div>

      {/* Events / Notable */}
      {perception.gemini_notable && (
        <div className="mt-2 text-xs text-[#8888aa] italic bg-[#1a1a2e] rounded p-2">
          {perception.gemini_notable}
        </div>
      )}
    </div>
  );
}
