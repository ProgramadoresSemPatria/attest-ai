"use client";

import { useVideoStream } from "@/hooks/useVideoStream";
import { cn } from "@/lib/utils";

type CameraPreviewProps = {
  stream: MediaStream | null;
  className?: string;
};

/**
 * Local-only camera thumbnail shown to the candidate during the assessment (BR-021).
 * The video stream stays strictly in the browser: never recorded, photographed, transmitted or stored.
 */
export function CameraPreview({ stream, className }: CameraPreviewProps) {
  const videoRef = useVideoStream(stream);
  if (stream === null) return null;

  return (
    <div
      className={cn(
        "relative flex h-9 w-12 shrink-0 overflow-hidden rounded-md border border-border bg-muted sm:h-10 sm:w-14",
        className,
      )}
      title="Prévia local da câmera — a imagem fica só no seu navegador"
    >
      <video
        ref={videoRef}
        autoPlay
        muted
        playsInline
        aria-label="Prévia local da câmera"
        className="size-full object-cover"
      />
      <span
        aria-hidden="true"
        className="absolute top-1 right-1 size-2 rounded-full bg-success ring-1 ring-background"
      />
      <span className="sr-only">Câmera ativa localmente (não é gravada nem enviada)</span>
    </div>
  );
}
