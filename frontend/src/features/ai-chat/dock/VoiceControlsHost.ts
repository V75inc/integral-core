import { createContext } from "react";

/** Stable dock-level host for the owning call's controls. Only the rendered
 * buttons move here; NativeVoiceControls keeps its transport and state. */
export const VoiceControlsHost = createContext<HTMLDivElement | null>(null);
