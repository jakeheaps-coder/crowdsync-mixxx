"use client";

import { useEffect, useRef, useState, useCallback } from "react";

const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws";
const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface DeckState {
  state: string;
  title: string;
  artist: string;
  bpm: number;
  key: string;
  position_sec: number;
  duration_sec: number;
  remaining_sec: number;
  progress: number;
  volume: number;
}

export interface PerceptionState {
  crowd_energy: number;
  energy_visual: number;
  energy_audio: number;
  energy_gemini: number;
  mood: string;
  events: string[];
  brightness: number;
  gemini_genre_suggestion: string | null;
  gemini_energy_trajectory: string | null;
  gemini_notable: string | null;
}

export interface EnergyTarget {
  target_energy: number;
  energy_range: [number, number];
  bpm_range: [number, number];
  genres: string[];
  phase: string;
  wave: string | null;
  crowd_energy: number;
  crowd_mood: string;
}

export interface TimelinePhase {
  name: string;
  description: string;
  duration_min: number;
  energy: number | string;
  is_current: boolean;
  completed: boolean;
  progress: number;
  remaining_min: number | null;
  is_special: boolean;
  designated_song: string | null;
  optional: boolean;
}

export interface TimelineState {
  event_type: string;
  started: boolean;
  current_phase: string | null;
  current_wave: string | null;
  phases: TimelinePhase[];
}

export interface DJState {
  mixer: {
    deck_a: DeckState;
    deck_b: DeckState;
    crossfader: number;
    active_deck: string;
    master_volume: number;
    is_running: boolean;
  };
  perception: PerceptionState;
  energy: EnergyTarget;
  timeline: TimelineState;
  is_transitioning: boolean;
}

export function useDJWebSocket() {
  const [state, setState] = useState<DJState | null>(null);
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    function connect() {
      const ws = new WebSocket(WS_URL);
      ws.onopen = () => setConnected(true);
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === "state") setState(data as DJState);
        } catch {}
      };
      ws.onclose = () => {
        setConnected(false);
        setTimeout(connect, 2000);
      };
      ws.onerror = () => ws.close();
      wsRef.current = ws;
    }
    connect();
    return () => { wsRef.current?.close(); };
  }, []);

  const send = useCallback((action: string, data?: Record<string, unknown>) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ action, ...data }));
    }
  }, []);

  return { state, connected, send };
}

// REST API helper
export async function api(path: string, method = "GET", body?: unknown) {
  const opts: RequestInit = { method };
  if (body) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(`${API_URL}${path}`, opts);
  return res.json();
}
