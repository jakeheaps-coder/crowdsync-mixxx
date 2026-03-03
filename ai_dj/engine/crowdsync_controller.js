// CrowdSync AI DJ — Mixxx MIDI Controller Script
//
// CC Mappings (0xB0):
//   1=Crossfader, 2/3=DeckVol, 4-9=EQ, 10/11=QuickFX, 12=MasterVol,
//   13/14=Pregain, 15=HeadVol, 16=HeadMix, 17=Balance,
//   20/21=Playposition, 30/31=Rate, 32/33=PitchAdjust,
//   40-51=FX1-3 Params, 60/61=BeatjumpSize, 70/71=Mute,
//   72/73=BrakeSpeed, 74/75=SamplerVol
//
// Note Mappings (0x90):
//   1-8=Play/Sync/Pause/Keylock, 10-13=Load, 20-29=Library, 30-31=AutoDJ,
//   32-33=BeatGrid, 34-47=DeckModes/Cue/PFL, 48-49=Brake, 50-62=FX Routing,
//   70-77=RateTemp/Spinback/SoftStart, 80-85=EQ Kill, 90-109=Loops,
//   110-113=BeatJump, 114-125=HotCues, 126-127=Samplers

var CrowdSync = {};

CrowdSync.brakeSpeed1 = 64;
CrowdSync.brakeSpeed2 = 64;

CrowdSync.init = function(id) {
    print("CrowdSync AI DJ controller initialized");
};

CrowdSync.shutdown = function() {
    print("CrowdSync AI DJ controller shutdown");
};

CrowdSync.cc = function(channel, control, value, status, group) {
    var n = value / 127.0;
    switch (control) {
        // Mixer
        case 1: engine.setValue("[Master]", "crossfader", (n * 2) - 1); break;
        case 2: engine.setValue("[Channel1]", "volume", n); break;
        case 3: engine.setValue("[Channel2]", "volume", n); break;
        // Deck 1 EQ
        case 4: engine.setValue("[EqualizerRack1_[Channel1]_Effect1]", "parameter1", n * 4); break;
        case 5: engine.setValue("[EqualizerRack1_[Channel1]_Effect1]", "parameter2", n * 4); break;
        case 6: engine.setValue("[EqualizerRack1_[Channel1]_Effect1]", "parameter3", n * 4); break;
        // Deck 2 EQ
        case 7: engine.setValue("[EqualizerRack1_[Channel2]_Effect1]", "parameter1", n * 4); break;
        case 8: engine.setValue("[EqualizerRack1_[Channel2]_Effect1]", "parameter2", n * 4); break;
        case 9: engine.setValue("[EqualizerRack1_[Channel2]_Effect1]", "parameter3", n * 4); break;
        // Quick Effects
        case 10: engine.setValue("[QuickEffectRack1_[Channel1]]", "super1", n); break;
        case 11: engine.setValue("[QuickEffectRack1_[Channel2]]", "super1", n); break;
        // Master Volume
        case 12: engine.setValue("[Master]", "volume", n); break;
        // Pregain
        case 13: engine.setValue("[Channel1]", "pregain", n * 4); break;
        case 14: engine.setValue("[Channel2]", "pregain", n * 4); break;
        // Headphone
        case 15: engine.setValue("[Master]", "headVolume", n); break;
        case 16: engine.setValue("[Master]", "headMix", n); break;
        // Master Balance
        case 17: engine.setValue("[Master]", "balance", (n * 2) - 1); break;
        // Playposition
        case 20: engine.setValue("[Channel1]", "playposition", n); break;
        case 21: engine.setValue("[Channel2]", "playposition", n); break;
        // Rate (tempo)
        case 30: engine.setValue("[Channel1]", "rate", (n * 2) - 1); break;
        case 31: engine.setValue("[Channel2]", "rate", (n * 2) - 1); break;
        // Pitch Adjust
        case 32: engine.setValue("[Channel1]", "pitch_adjust", (n * 2) - 1); break;
        case 33: engine.setValue("[Channel2]", "pitch_adjust", (n * 2) - 1); break;
        // FX Unit 1
        case 40: engine.setValue("[EffectRack1_EffectUnit1]", "mix", n); break;
        case 41: engine.setValue("[EffectRack1_EffectUnit1]", "super1", n); break;
        case 42: engine.setValue("[EffectRack1_EffectUnit1_Effect1]", "parameter1", n); break;
        case 43: engine.setValue("[EffectRack1_EffectUnit1_Effect1]", "parameter2", n); break;
        // FX Unit 2
        case 44: engine.setValue("[EffectRack1_EffectUnit2]", "mix", n); break;
        case 45: engine.setValue("[EffectRack1_EffectUnit2]", "super1", n); break;
        case 46: engine.setValue("[EffectRack1_EffectUnit2_Effect1]", "parameter1", n); break;
        case 47: engine.setValue("[EffectRack1_EffectUnit2_Effect1]", "parameter2", n); break;
        // FX Unit 3
        case 48: engine.setValue("[EffectRack1_EffectUnit3]", "mix", n); break;
        case 49: engine.setValue("[EffectRack1_EffectUnit3]", "super1", n); break;
        case 50: engine.setValue("[EffectRack1_EffectUnit3_Effect1]", "parameter1", n); break;
        case 51: engine.setValue("[EffectRack1_EffectUnit3_Effect1]", "parameter2", n); break;
        // Beatjump Size (0-127 maps to 0.5-256 beats: 2^(round(n*9)-1))
        case 60: engine.setValue("[Channel1]", "beatjump_size", Math.pow(2, Math.round(n * 9) - 1)); break;
        case 61: engine.setValue("[Channel2]", "beatjump_size", Math.pow(2, Math.round(n * 9) - 1)); break;
        // Mute
        case 70: engine.setValue("[Channel1]", "mute", n > 0.5 ? 1 : 0); break;
        case 71: engine.setValue("[Channel2]", "mute", n > 0.5 ? 1 : 0); break;
        // Brake Speed (stored for use by brake notes)
        case 72: CrowdSync.brakeSpeed1 = value; break;
        case 73: CrowdSync.brakeSpeed2 = value; break;
        // Sampler Volume
        case 74: engine.setValue("[Sampler1]", "volume", n); break;
        case 75: engine.setValue("[Sampler2]", "volume", n); break;
    }
};

CrowdSync.note = function(channel, control, value, status, group) {
    if (value === 0) return;
    var cur;
    switch (control) {
        // Play / Pause
        case 1: engine.setValue("[Channel1]", "play", 1); break;
        case 2: engine.setValue("[Channel2]", "play", 1); break;
        // Sync
        case 3: engine.setValue("[Channel1]", "sync_enabled", 1); break;
        case 4: engine.setValue("[Channel2]", "sync_enabled", 1); break;
        // Pause
        case 5: engine.setValue("[Channel1]", "play", 0); break;
        case 6: engine.setValue("[Channel2]", "play", 0); break;
        // Keylock
        case 7: engine.setValue("[Channel1]", "keylock", 1); break;
        case 8: engine.setValue("[Channel2]", "keylock", 1); break;
        // Load tracks
        case 10: engine.setValue("[Channel1]", "LoadSelectedTrack", 1); break;
        case 11: engine.setValue("[Channel2]", "LoadSelectedTrack", 1); break;
        case 12: engine.setValue("[Channel1]", "LoadSelectedTrackAndPlay", 1); break;
        case 13: engine.setValue("[Channel2]", "LoadSelectedTrackAndPlay", 1); break;
        // Library navigation
        case 20: engine.setValue("[Library]", "MoveDown", 1); break;
        case 21: engine.setValue("[Library]", "MoveUp", 1); break;
        case 22: engine.setValue("[Library]", "GoToItem", 1); break;
        case 23: engine.setValue("[Library]", "MoveFocusForward", 1); break;
        case 24: engine.setValue("[Library]", "MoveLeft", 1); break;
        case 25: engine.setValue("[Library]", "MoveRight", 1); break;
        case 26: engine.setValue("[Library]", "ScrollDown", 1); break;
        case 27: engine.setValue("[Library]", "ScrollUp", 1); break;
        case 28: engine.setValue("[Library]", "AutoDJAddTop", 1); break;
        case 29: engine.setValue("[Library]", "AutoDJAddBottom", 1); break;
        // Auto DJ
        case 30: engine.setValue("[AutoDJ]", "enabled", 1); break;
        case 31: engine.setValue("[AutoDJ]", "skip_next", 1); break;
        // Beat Grid
        case 32: engine.setValue("[Channel1]", "beats_adjust_faster", 1); break;
        case 33: engine.setValue("[Channel2]", "beats_adjust_faster", 1); break;
        // Quantize
        case 34: engine.setValue("[Channel1]", "quantize", 1); break;
        case 35: engine.setValue("[Channel2]", "quantize", 1); break;
        // Slip Mode (toggle)
        case 36:
            cur = engine.getValue("[Channel1]", "slip_enabled");
            engine.setValue("[Channel1]", "slip_enabled", cur ? 0 : 1);
            break;
        case 37:
            cur = engine.getValue("[Channel2]", "slip_enabled");
            engine.setValue("[Channel2]", "slip_enabled", cur ? 0 : 1);
            break;
        // Reverse (toggle)
        case 38:
            cur = engine.getValue("[Channel1]", "reverse");
            engine.setValue("[Channel1]", "reverse", cur ? 0 : 1);
            break;
        case 39:
            cur = engine.getValue("[Channel2]", "reverse");
            engine.setValue("[Channel2]", "reverse", cur ? 0 : 1);
            break;
        // Cue Set
        case 40: engine.setValue("[Channel1]", "cue_set", 1); break;
        case 41: engine.setValue("[Channel2]", "cue_set", 1); break;
        // Cue Go To And Play
        case 42: engine.setValue("[Channel1]", "cue_gotoandplay", 1); break;
        case 43: engine.setValue("[Channel2]", "cue_gotoandplay", 1); break;
        // Cue Go To And Stop
        case 44: engine.setValue("[Channel1]", "cue_gotoandstop", 1); break;
        case 45: engine.setValue("[Channel2]", "cue_gotoandstop", 1); break;
        // PFL / Headphone Cue (toggle)
        case 46:
            cur = engine.getValue("[Channel1]", "pfl");
            engine.setValue("[Channel1]", "pfl", cur ? 0 : 1);
            break;
        case 47:
            cur = engine.getValue("[Channel2]", "pfl");
            engine.setValue("[Channel2]", "pfl", cur ? 0 : 1);
            break;
        // Brake
        case 48: engine.brake(1, true, CrowdSync.brakeSpeed1 / 127.0 * 2.0 + 0.5); break;
        case 49: engine.brake(2, true, CrowdSync.brakeSpeed2 / 127.0 * 2.0 + 0.5); break;
        // FX1 Routing
        case 50:
            cur = engine.getValue("[EffectRack1_EffectUnit1]", "group_[Channel1]_enable");
            engine.setValue("[EffectRack1_EffectUnit1]", "group_[Channel1]_enable", cur ? 0 : 1);
            break;
        case 51:
            cur = engine.getValue("[EffectRack1_EffectUnit1]", "group_[Channel2]_enable");
            engine.setValue("[EffectRack1_EffectUnit1]", "group_[Channel2]_enable", cur ? 0 : 1);
            break;
        case 52:
            cur = engine.getValue("[EffectRack1_EffectUnit1_Effect1]", "enabled");
            engine.setValue("[EffectRack1_EffectUnit1_Effect1]", "enabled", cur ? 0 : 1);
            break;
        case 53: engine.setValue("[EffectRack1_EffectUnit1]", "next_chain", 1); break;
        case 54: engine.setValue("[EffectRack1_EffectUnit1]", "prev_chain", 1); break;
        // FX2 Routing
        case 55:
            cur = engine.getValue("[EffectRack1_EffectUnit2]", "group_[Channel1]_enable");
            engine.setValue("[EffectRack1_EffectUnit2]", "group_[Channel1]_enable", cur ? 0 : 1);
            break;
        case 56:
            cur = engine.getValue("[EffectRack1_EffectUnit2]", "group_[Channel2]_enable");
            engine.setValue("[EffectRack1_EffectUnit2]", "group_[Channel2]_enable", cur ? 0 : 1);
            break;
        case 57:
            cur = engine.getValue("[EffectRack1_EffectUnit2_Effect1]", "enabled");
            engine.setValue("[EffectRack1_EffectUnit2_Effect1]", "enabled", cur ? 0 : 1);
            break;
        case 58: engine.setValue("[EffectRack1_EffectUnit2]", "next_chain", 1); break;
        case 59: engine.setValue("[EffectRack1_EffectUnit2]", "prev_chain", 1); break;
        // FX3 Routing
        case 60:
            cur = engine.getValue("[EffectRack1_EffectUnit3]", "group_[Channel1]_enable");
            engine.setValue("[EffectRack1_EffectUnit3]", "group_[Channel1]_enable", cur ? 0 : 1);
            break;
        case 61:
            cur = engine.getValue("[EffectRack1_EffectUnit3]", "group_[Channel2]_enable");
            engine.setValue("[EffectRack1_EffectUnit3]", "group_[Channel2]_enable", cur ? 0 : 1);
            break;
        case 62:
            cur = engine.getValue("[EffectRack1_EffectUnit3_Effect1]", "enabled");
            engine.setValue("[EffectRack1_EffectUnit3_Effect1]", "enabled", cur ? 0 : 1);
            break;
        // Rate Temp
        case 70: engine.setValue("[Channel1]", "rate_temp_up", 1); break;
        case 71: engine.setValue("[Channel2]", "rate_temp_up", 1); break;
        case 72: engine.setValue("[Channel1]", "rate_temp_down", 1); break;
        case 73: engine.setValue("[Channel2]", "rate_temp_down", 1); break;
        // Spinback
        case 74: engine.spinback(1, true, 1.8); break;
        case 75: engine.spinback(2, true, 1.8); break;
        // Soft Start
        case 76: engine.softStart(1, true, 1.0); break;
        case 77: engine.softStart(2, true, 1.0); break;
        // EQ Kill Switches (toggle) — Deck 1
        case 80:
            cur = engine.getValue("[Channel1]", "filterLowKill");
            engine.setValue("[Channel1]", "filterLowKill", cur ? 0 : 1);
            break;
        case 81:
            cur = engine.getValue("[Channel1]", "filterMidKill");
            engine.setValue("[Channel1]", "filterMidKill", cur ? 0 : 1);
            break;
        case 82:
            cur = engine.getValue("[Channel1]", "filterHighKill");
            engine.setValue("[Channel1]", "filterHighKill", cur ? 0 : 1);
            break;
        // EQ Kill Switches (toggle) — Deck 2
        case 83:
            cur = engine.getValue("[Channel2]", "filterLowKill");
            engine.setValue("[Channel2]", "filterLowKill", cur ? 0 : 1);
            break;
        case 84:
            cur = engine.getValue("[Channel2]", "filterMidKill");
            engine.setValue("[Channel2]", "filterMidKill", cur ? 0 : 1);
            break;
        case 85:
            cur = engine.getValue("[Channel2]", "filterHighKill");
            engine.setValue("[Channel2]", "filterHighKill", cur ? 0 : 1);
            break;
        // Loops — Deck 1
        case 90: engine.setValue("[Channel1]", "beatloop_1_toggle", 1); break;
        case 91: engine.setValue("[Channel1]", "beatloop_2_toggle", 1); break;
        case 92: engine.setValue("[Channel1]", "beatloop_4_toggle", 1); break;
        case 93: engine.setValue("[Channel1]", "beatloop_8_toggle", 1); break;
        case 94: engine.setValue("[Channel1]", "beatloop_16_toggle", 1); break;
        case 95: engine.setValue("[Channel1]", "beatloop_32_toggle", 1); break;
        case 96: engine.setValue("[Channel1]", "loop_double", 1); break;
        case 97: engine.setValue("[Channel1]", "loop_halve", 1); break;
        case 98: engine.setValue("[Channel1]", "reloop_toggle", 1); break;
        case 99: engine.setValue("[Channel1]", "loop_in", 1); break;
        // Loops — Deck 2
        case 100: engine.setValue("[Channel2]", "beatloop_1_toggle", 1); break;
        case 101: engine.setValue("[Channel2]", "beatloop_2_toggle", 1); break;
        case 102: engine.setValue("[Channel2]", "beatloop_4_toggle", 1); break;
        case 103: engine.setValue("[Channel2]", "beatloop_8_toggle", 1); break;
        case 104: engine.setValue("[Channel2]", "beatloop_16_toggle", 1); break;
        case 105: engine.setValue("[Channel2]", "beatloop_32_toggle", 1); break;
        case 106: engine.setValue("[Channel2]", "loop_double", 1); break;
        case 107: engine.setValue("[Channel2]", "loop_halve", 1); break;
        case 108: engine.setValue("[Channel2]", "reloop_toggle", 1); break;
        case 109: engine.setValue("[Channel2]", "loop_in", 1); break;
        // Beat Jump
        case 110: engine.setValue("[Channel1]", "beatjump_forward", 1); break;
        case 111: engine.setValue("[Channel1]", "beatjump_backward", 1); break;
        case 112: engine.setValue("[Channel2]", "beatjump_forward", 1); break;
        case 113: engine.setValue("[Channel2]", "beatjump_backward", 1); break;
        // Hot Cues — Deck 1
        case 114: engine.setValue("[Channel1]", "hotcue_1_activate", 1); break;
        case 115: engine.setValue("[Channel1]", "hotcue_2_activate", 1); break;
        case 116: engine.setValue("[Channel1]", "hotcue_3_activate", 1); break;
        case 117: engine.setValue("[Channel1]", "hotcue_4_activate", 1); break;
        case 118: engine.setValue("[Channel1]", "hotcue_1_clear", 1); break;
        case 119: engine.setValue("[Channel1]", "hotcue_2_clear", 1); break;
        // Hot Cues — Deck 2
        case 120: engine.setValue("[Channel2]", "hotcue_1_activate", 1); break;
        case 121: engine.setValue("[Channel2]", "hotcue_2_activate", 1); break;
        case 122: engine.setValue("[Channel2]", "hotcue_3_activate", 1); break;
        case 123: engine.setValue("[Channel2]", "hotcue_4_activate", 1); break;
        case 124: engine.setValue("[Channel2]", "hotcue_1_clear", 1); break;
        case 125: engine.setValue("[Channel2]", "hotcue_2_clear", 1); break;
        // Samplers
        case 126: engine.setValue("[Sampler1]", "play", 1); break;
        case 127: engine.setValue("[Sampler2]", "play", 1); break;
    }
};
