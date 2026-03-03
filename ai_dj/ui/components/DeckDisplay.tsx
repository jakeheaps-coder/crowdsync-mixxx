"use client";

import { DeckState } from "@/lib/ws";

function formatTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export default function DeckDisplay({
  deck,
  label,
  isActive,
}: {
  deck: DeckState;
  label: string;
  isActive: boolean;
}) {
  const isEmpty = deck.state === "empty";

  return (
    <div
      className={`rounded-xl p-4 border transition-all ${
        isActive
          ? "border-[#4f8fff]/50 bg-[#1a1a2e]"
          : "border-[#2a2a3e] bg-[#14141f]"
      }`}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span
            className={`text-xs font-bold px-2 py-0.5 rounded ${
              isActive ? "bg-[#4f8fff] text-white" : "bg-[#2a2a3e] text-[#8888aa]"
            }`}
          >
            DECK {label}
          </span>
          <span
            className={`w-2 h-2 rounded-full ${
              deck.state === "playing"
                ? "bg-[#22c55e] animate-pulse"
                : "bg-[#333]"
            }`}
          />
        </div>
        <div className="flex gap-2 text-xs text-[#8888aa]">
          {deck.bpm > 0 && (
            <span className="bg-[#2a2a3e] px-2 py-0.5 rounded">
              {deck.bpm.toFixed(1)} BPM
            </span>
          )}
          {deck.key && (
            <span className="bg-[#2a2a3e] px-2 py-0.5 rounded">
              {deck.key}
            </span>
          )}
        </div>
      </div>

      {/* Track Info */}
      <div className="mb-3">
        {isEmpty ? (
          <div className="text-[#555] text-sm italic">No track loaded</div>
        ) : (
          <>
            <div className="text-white font-semibold text-sm truncate">
              {deck.title}
            </div>
            <div className="text-[#8888aa] text-xs truncate">{deck.artist}</div>
          </>
        )}
      </div>

      {/* Progress Bar */}
      <div className="mb-2">
        <div className="w-full h-1.5 bg-[#2a2a3e] rounded-full overflow-hidden">
          <div
            className="h-full bg-gradient-to-r from-[#4f8fff] to-[#8b5cf6] rounded-full transition-all duration-300"
            style={{ width: `${deck.progress * 100}%` }}
          />
        </div>
      </div>

      {/* Time */}
      <div className="flex justify-between text-xs text-[#8888aa]">
        <span>{formatTime(deck.position_sec)}</span>
        <span>-{formatTime(deck.remaining_sec)}</span>
      </div>
    </div>
  );
}
