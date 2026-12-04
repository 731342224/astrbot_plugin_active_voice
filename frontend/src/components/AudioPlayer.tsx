import { useEffect, useRef, useState } from "react";
import { Pause, Play, Volume2 } from "lucide-react";

interface AudioPlayerProps {
  src: string;
  formatLabel: string;
  byteSize: number;
  ttsMs: number;
  providerId: string;
}

function formatSeconds(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function AudioPlayer({
  src,
  formatLabel,
  byteSize,
  ttsMs,
  providerId,
}: AudioPlayerProps) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    const el = audioRef.current;
    if (el) {
      el.load();
    }
  }, [src]);

  const togglePlay = async () => {
    const el = audioRef.current;
    if (!el) return;
    if (el.paused) {
      try {
        await el.play();
        setPlaying(true);
      } catch {
        setPlaying(false);
      }
    } else {
      el.pause();
      setPlaying(false);
    }
  };

  const handleSeek = (val: number) => {
    const el = audioRef.current;
    if (!el) return;
    el.currentTime = val;
    setCurrentTime(val);
  };

  const sizeKb = Math.max(1, Math.round(byteSize / 1024));

  return (
    <div className="panel-subtle rounded-xl p-3 space-y-2.5">
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || 0)}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime || 0)}
        onEnded={() => {
          setPlaying(false);
          setCurrentTime(0);
        }}
        onPause={() => setPlaying(false)}
        onPlay={() => setPlaying(true)}
      />

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={togglePlay}
          className="min-h-[44px] min-w-[44px] rounded-xl btn-accent flex items-center justify-center shrink-0"
          aria-label={playing ? "暂停试听" : "播放试听"}
        >
          {playing ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4 ml-0.5" />}
        </button>

        <div className="flex-1 min-w-0 space-y-1">
          <input
            type="range"
            min={0}
            max={duration > 0 ? duration : 1}
            step={0.05}
            value={Math.min(currentTime, duration || 1)}
            onChange={(e) => handleSeek(Number(e.target.value))}
            className="w-full h-1.5 rounded-lg appearance-none cursor-pointer accent-[var(--accent)] bg-[var(--border-strong)]"
          />
          <div className="flex items-center justify-between text-[11px] font-mono text-[var(--text-muted)]">
            <span>
              {formatSeconds(currentTime)} / {formatSeconds(duration)}
            </span>
            <span className="flex items-center gap-1.5 truncate">
              <Volume2 className="w-3 h-3 shrink-0" />
              {providerId || "default"} · {formatLabel.toUpperCase()} · {sizeKb} KB · {ttsMs} ms
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
