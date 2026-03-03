"use client";

export default function OverridePanel({
  onSkip,
  onNudgeUp,
  onNudgeDown,
  isTransitioning,
}: {
  onSkip: () => void;
  onNudgeUp: () => void;
  onNudgeDown: () => void;
  isTransitioning: boolean;
}) {
  return (
    <div className="flex items-center gap-3">
      <button
        onClick={onSkip}
        className="px-4 py-2 bg-[#ef4444]/20 border border-[#ef4444]/40 text-[#ef4444] rounded-lg text-sm font-medium hover:bg-[#ef4444]/30 transition-all"
      >
        ⏭ Skip
      </button>

      <div className="flex items-center gap-1 bg-[#14141f] border border-[#2a2a3e] rounded-lg overflow-hidden">
        <button
          onClick={onNudgeDown}
          className="px-3 py-2 text-sm text-[#8888aa] hover:text-white hover:bg-[#2a2a3e] transition-all"
        >
          ↓ Energy
        </button>
        <div className="w-px h-6 bg-[#2a2a3e]" />
        <button
          onClick={onNudgeUp}
          className="px-3 py-2 text-sm text-[#8888aa] hover:text-white hover:bg-[#2a2a3e] transition-all"
        >
          Energy ↑
        </button>
      </div>

      {isTransitioning && (
        <div className="flex items-center gap-2 px-3 py-2 bg-[#4f8fff]/10 border border-[#4f8fff]/30 rounded-lg">
          <div className="w-2 h-2 bg-[#4f8fff] rounded-full animate-pulse" />
          <span className="text-xs text-[#4f8fff] font-medium">Transitioning</span>
        </div>
      )}
    </div>
  );
}
