"use client";

const PRESETS = [
  { id: "chill", label: "Chill", icon: "🌙", color: "#8b5cf6" },
  { id: "warm_up", label: "Warm Up", icon: "☀️", color: "#f59e0b" },
  { id: "build", label: "Build", icon: "📈", color: "#4f8fff" },
  { id: "peak", label: "Peak", icon: "🔥", color: "#ef4444" },
  { id: "cooldown", label: "Cooldown", icon: "🌊", color: "#06b6d4" },
];

export default function PresetBar({
  activePreset,
  onSelect,
}: {
  activePreset: string;
  onSelect: (preset: string) => void;
}) {
  return (
    <div className="flex gap-2">
      {PRESETS.map((p) => {
        const isActive = activePreset === p.id;
        return (
          <button
            key={p.id}
            onClick={() => onSelect(p.id)}
            className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-all ${
              isActive
                ? "text-white shadow-lg scale-105"
                : "text-[#8888aa] bg-[#14141f] border border-[#2a2a3e] hover:border-[#3a3a4e]"
            }`}
            style={
              isActive
                ? { backgroundColor: p.color + "33", borderColor: p.color, border: `1px solid ${p.color}` }
                : undefined
            }
          >
            <span>{p.icon}</span>
            <span>{p.label}</span>
          </button>
        );
      })}
    </div>
  );
}
