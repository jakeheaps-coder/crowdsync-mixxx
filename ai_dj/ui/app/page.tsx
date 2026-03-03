"use client";

import { useState } from "react";
import { useDJWebSocket, api, type DJState } from "@/lib/ws";

const PHASE_LABELS: Record<string, { icon: string; label: string }> = {
  cocktail_hour: { icon: "🍸", label: "Cocktail" },
  grand_entrance: { icon: "🎉", label: "Entrance" },
  first_dance: { icon: "💃", label: "First Dance" },
  parent_dances: { icon: "🥹", label: "Parents" },
  dinner: { icon: "🍽", label: "Dinner" },
  toasts: { icon: "🥂", label: "Toasts" },
  cake_cutting: { icon: "🎂", label: "Cake" },
  bouquet_garter: { icon: "💐", label: "Bouquet" },
  open_dancing: { icon: "🔥", label: "Dancing" },
  last_dance: { icon: "🌙", label: "Last Dance" },
  send_off: { icon: "✨", label: "Send Off" },
};

const MOOD_COLORS: Record<string, string> = {
  euphoric: "#22c55e", excited: "#4ade80", engaged: "#4f8fff",
  neutral: "#8888aa", bored: "#f97316", leaving: "#ef4444",
};

function fmt(sec: number) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export default function Home() {
  const { state, connected, send } = useDJWebSocket();
  const [requestTitle, setRequestTitle] = useState("");
  const [requestStatus, setRequestStatus] = useState("");

  if (!connected || !state) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="text-center">
          <div className="text-5xl mb-4">🎧</div>
          <h1 className="text-2xl font-bold mb-2">CrowdSync AI DJ</h1>
          <div className="flex items-center justify-center gap-2 text-[#8888aa]">
            <div className="w-2 h-2 bg-[#f97316] rounded-full animate-pulse" />
            <span className="text-sm">Connecting to server...</span>
          </div>
          <p className="text-xs text-[#555] mt-6">python -m api.server</p>
        </div>
      </div>
    );
  }

  const { mixer, perception, energy, timeline, is_transitioning } = state;
  const currentPhase = PHASE_LABELS[timeline.current_phase || ""] || { icon: "⏸", label: "Not Started" };

  async function submitRequest() {
    if (!requestTitle.trim()) return;
    const res = await api(`/api/request?title=${encodeURIComponent(requestTitle)}&requester=DJ`, "POST");
    setRequestStatus(res.status === "approved" ? "Queued!" : res.rejection_reason || "Rejected");
    setRequestTitle("");
    setTimeout(() => setRequestStatus(""), 3000);
  }

  return (
    <div className="max-w-6xl mx-auto p-4 space-y-4">

      {/* HEADER */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-xl font-bold">🎧 CrowdSync</span>
          <span className={`text-xs px-2 py-0.5 rounded-full ${mixer.is_running ? "bg-[#22c55e]/20 text-[#22c55e]" : "bg-[#555]/20 text-[#555]"}`}>
            {mixer.is_running ? "LIVE" : "STOPPED"}
          </span>
          {is_transitioning && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-[#4f8fff]/20 text-[#4f8fff] animate-pulse">MIXING</span>
          )}
        </div>
        <div className="flex gap-2">
          <button onClick={() => api("/api/event/start", "POST")} className="px-3 py-1.5 text-xs rounded-lg bg-[#4f8fff]/10 text-[#4f8fff] border border-[#4f8fff]/30 hover:bg-[#4f8fff]/20">Start Event</button>
          <button onClick={() => api("/api/autodj/start", "POST")} className="px-3 py-1.5 text-xs rounded-lg bg-[#8b5cf6]/10 text-[#8b5cf6] border border-[#8b5cf6]/30 hover:bg-[#8b5cf6]/20">Auto-DJ</button>
        </div>
      </div>

      {/* TIMELINE */}
      <div className="bg-[#14141f] rounded-xl border border-[#2a2a3e] p-3">
        <div className="flex items-center gap-2 mb-2">
          <span className="text-lg">{currentPhase.icon}</span>
          <span className="font-semibold text-sm">{currentPhase.label}</span>
          {timeline.current_wave && (
            <span className="text-xs text-[#8888aa] bg-[#2a2a3e] px-2 py-0.5 rounded">{timeline.current_wave.replace(/_/g, " ")}</span>
          )}
        </div>
        <div className="flex gap-1 overflow-x-auto pb-1">
          {timeline.phases.map((p) => {
            const info = PHASE_LABELS[p.name] || { icon: "?", label: p.name };
            return (
              <button key={p.name} onClick={() => api(`/api/event/phase/${p.name}`, "POST")}
                className={`flex-shrink-0 flex items-center gap-1 px-2 py-1.5 rounded-lg text-xs transition-all ${
                  p.is_current ? "bg-[#4f8fff]/20 border border-[#4f8fff]/50 text-white"
                  : p.completed ? "bg-[#1a1a2e] text-[#444] border border-transparent"
                  : "bg-[#1a1a2e] text-[#8888aa] border border-[#2a2a3e] hover:border-[#3a3a4e]"
                }`}>
                <span>{info.icon}</span>
                <span className="hidden sm:inline">{info.label}</span>
                {p.is_current && p.remaining_min !== null && (
                  <span className="text-[10px] text-[#4f8fff]">{Math.round(p.remaining_min)}m</span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* DECKS */}
      <div className="grid grid-cols-2 gap-3">
        {(["deck_a", "deck_b"] as const).map((key) => {
          const dk = mixer[key];
          const label = key === "deck_a" ? "A" : "B";
          const isActive = mixer.active_deck === label;
          const cleanTitle = dk.title.replace(/\(Official.*?\)/gi, "").replace(/\[Official.*?\]/gi, "").trim();
          const cleanArtist = dk.artist.replace(/^DJ - /, "");
          return (
            <div key={key} className={`rounded-xl p-3 border ${isActive ? "border-[#4f8fff]/40 bg-[#1a1a2e]" : "border-[#2a2a3e] bg-[#14141f]"}`}>
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${isActive ? "bg-[#4f8fff] text-white" : "bg-[#2a2a3e] text-[#666]"}`}>{label}</span>
                  {dk.state === "playing" && <div className="w-1.5 h-1.5 bg-[#22c55e] rounded-full animate-pulse" />}
                </div>
                <div className="flex gap-1.5">
                  {dk.bpm > 0 && <span className="text-[10px] bg-[#2a2a3e] px-1.5 py-0.5 rounded text-[#8888aa]">{dk.bpm.toFixed(0)}</span>}
                  {dk.key && <span className="text-[10px] bg-[#2a2a3e] px-1.5 py-0.5 rounded text-[#8888aa]">{dk.key}</span>}
                </div>
              </div>
              {dk.state === "empty" ? (
                <div className="text-[#444] text-xs italic h-10 flex items-center">Empty</div>
              ) : (
                <>
                  <div className="text-white text-sm font-medium truncate">{cleanTitle || dk.title}</div>
                  <div className="text-[#8888aa] text-xs truncate mb-2">{cleanArtist || dk.artist}</div>
                </>
              )}
              <div className="w-full h-1 bg-[#2a2a3e] rounded-full overflow-hidden mb-1">
                <div className="h-full bg-gradient-to-r from-[#4f8fff] to-[#8b5cf6] rounded-full transition-all duration-500" style={{ width: `${dk.progress * 100}%` }} />
              </div>
              <div className="flex justify-between text-[10px] text-[#666]">
                <span>{fmt(dk.position_sec)}</span>
                <span>-{fmt(dk.remaining_sec)}</span>
              </div>
            </div>
          );
        })}
      </div>

      {/* CROSSFADER */}
      <div className="flex items-center gap-3 px-2">
        <span className="text-[10px] text-[#666] w-4">A</span>
        <input type="range" min="0" max="100" value={mixer.crossfader * 100}
          onChange={(e) => send("crossfader", { value: parseInt(e.target.value) / 100 })}
          className="flex-1 h-1.5 bg-[#2a2a3e] rounded-full appearance-none cursor-pointer [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:w-3 [&::-webkit-slider-thumb]:h-3 [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:bg-[#4f8fff]" />
        <span className="text-[10px] text-[#666] w-4 text-right">B</span>
      </div>

      {/* CROWD + TARGET */}
      <div className="grid grid-cols-3 gap-3">
        <div className="col-span-2 bg-[#14141f] rounded-xl border border-[#2a2a3e] p-3">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-bold text-[#8888aa] uppercase tracking-wider">Crowd</span>
            <span className="text-xs px-2 py-0.5 rounded"
              style={{ backgroundColor: (MOOD_COLORS[perception.mood] || "#888") + "22", color: MOOD_COLORS[perception.mood] || "#888" }}>
              {perception.mood} {perception.gemini_energy_trajectory === "up" ? "↑" : perception.gemini_energy_trajectory === "down" ? "↓" : "→"}
            </span>
          </div>
          <div className="flex items-center gap-3 mb-2">
            <span className="text-2xl font-bold tabular-nums" style={{ color: MOOD_COLORS[perception.mood] || "#888" }}>
              {Math.round(perception.crowd_energy)}
            </span>
            <div className="flex-1 h-2.5 bg-[#2a2a3e] rounded-full overflow-hidden">
              <div className="h-full rounded-full transition-all duration-500"
                style={{ width: `${perception.crowd_energy}%`, background: `linear-gradient(90deg, #4f8fff, ${MOOD_COLORS[perception.mood] || "#888"})` }} />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-1.5 text-[10px]">
            {[["Visual", perception.energy_visual], ["Audio", perception.energy_audio], ["Gemini", perception.energy_gemini]].map(([label, val]) => (
              <div key={label as string} className="bg-[#1a1a2e] rounded p-1.5">
                <div className="text-[#666]">{label as string}</div>
                <div className="font-mono">{(val as number).toFixed(0)}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-[#14141f] rounded-xl border border-[#2a2a3e] p-3">
          <span className="text-xs font-bold text-[#8888aa] uppercase tracking-wider">AI Target</span>
          <div className="mt-2 space-y-1.5 text-xs">
            {[
              ["Energy", `${(energy.target_energy * 100).toFixed(0)}%`],
              ["BPM", `${energy.bpm_range[0]}-${energy.bpm_range[1]}`],
              ["Phase", energy.phase?.replace(/_/g, " ")],
              ["Genres", energy.genres?.slice(0, 2).join(", ")],
            ].map(([k, v]) => (
              <div key={k} className="flex justify-between">
                <span className="text-[#666]">{k}</span>
                <span className="text-right truncate max-w-[90px] font-mono text-[10px]">{v}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* CONTROLS */}
      <div className="flex flex-wrap gap-2">
        <button onClick={() => api("/api/mixer/pause", "POST")} className="px-3 py-2 text-xs rounded-lg bg-[#fbbf24]/10 text-[#fbbf24] border border-[#fbbf24]/30 hover:bg-[#fbbf24]/20">⏸ Pause</button>
        <button onClick={() => api("/api/mc/announce", "POST")} className="px-3 py-2 text-xs rounded-lg bg-[#f97316]/10 text-[#f97316] border border-[#f97316]/30 hover:bg-[#f97316]/20">🎤 MC</button>
        <button onClick={() => api("/api/mc/resume", "POST")} className="px-3 py-2 text-xs rounded-lg bg-[#22c55e]/10 text-[#22c55e] border border-[#22c55e]/30 hover:bg-[#22c55e]/20">▶ Resume</button>
        <div className="w-px h-8 bg-[#2a2a3e]" />
        <button onClick={() => send("nudge_down")} className="px-3 py-2 text-xs rounded-lg bg-[#14141f] text-[#8888aa] border border-[#2a2a3e] hover:border-[#3a3a4e]">↓ Energy</button>
        <button onClick={() => send("nudge_up")} className="px-3 py-2 text-xs rounded-lg bg-[#14141f] text-[#8888aa] border border-[#2a2a3e] hover:border-[#3a3a4e]">Energy ↑</button>
        <div className="w-px h-8 bg-[#2a2a3e]" />
        <button onClick={() => send("skip")} className="px-3 py-2 text-xs rounded-lg bg-[#ef4444]/10 text-[#ef4444] border border-[#ef4444]/30 hover:bg-[#ef4444]/20">⏭ Skip</button>
        <button onClick={() => api("/api/event/advance", "POST")} className="px-3 py-2 text-xs rounded-lg bg-[#8b5cf6]/10 text-[#8b5cf6] border border-[#8b5cf6]/30 hover:bg-[#8b5cf6]/20">⏩ Next Phase</button>
      </div>

      {/* SONG REQUEST */}
      <div className="bg-[#14141f] rounded-xl border border-[#2a2a3e] p-3">
        <span className="text-xs font-bold text-[#8888aa] uppercase tracking-wider mb-2 block">Song Request</span>
        <div className="flex gap-2">
          <input value={requestTitle} onChange={(e) => setRequestTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submitRequest()}
            placeholder="Song title or artist..."
            className="flex-1 bg-[#1a1a2e] border border-[#2a2a3e] rounded-lg px-3 py-2 text-sm text-white placeholder-[#555] focus:outline-none focus:border-[#4f8fff]/50" />
          <button onClick={submitRequest}
            className="px-4 py-2 text-xs rounded-lg bg-[#4f8fff]/10 text-[#4f8fff] border border-[#4f8fff]/30 hover:bg-[#4f8fff]/20 font-medium">
            Request
          </button>
        </div>
        {requestStatus && <div className={`mt-2 text-xs ${requestStatus === "Queued!" ? "text-[#22c55e]" : "text-[#ef4444]"}`}>{requestStatus}</div>}
      </div>

      {perception.gemini_genre_suggestion && (
        <div className="text-center text-xs text-[#8b5cf6] bg-[#8b5cf6]/10 rounded-lg py-2 border border-[#8b5cf6]/20">
          Gemini suggests: <strong>{perception.gemini_genre_suggestion}</strong>
        </div>
      )}
    </div>
  );
}
