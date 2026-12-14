"use client";

import { useEffect, useRef } from "react";

/** Binds a local `MediaStream` to a `<video>` element for the self-preview only (BR-021). */
export function useVideoStream(stream: MediaStream | null) {
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.srcObject = stream;
    return () => {
      video.srcObject = null;
    };
  }, [stream]);

  return videoRef;
}
